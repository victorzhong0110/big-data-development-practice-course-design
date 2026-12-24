package movies

import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import org.apache.spark.ml.classification.LogisticRegression
import org.apache.spark.ml.feature.VectorAssembler
import org.apache.spark.storage.StorageLevel
import movies.Recall.Entry
import movies.Rank.Candidate

/** Paired validation only. Does not publish or read the test window. */
object FusionStudy extends Serializable {
  case class Result(uid:Int,method:String,n:Double,r:Double,hits:Int,keep:Int,slots:Int,truth:Int,ids:Seq[Int])
  def features(e:Entry):Array[Double]={
    def reciprocal(k:Int)=if(k==0) 0.0 else 1.0/(60+k)
    Array(e.logSupport,e.quality,e.matchScore,e.activity,reciprocal(e.i),reciprocal(e.a),reciprocal(e.t))
  }
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("paired-fusion").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val out=args(0)+"/fusion/"+s.sparkContext.applicationId
      val paths=args.tail.map(p=>args(0)+"/"+p)
      val Array(early,now)=paths
      val Array(past,valid)=paths.map(p=>s.read.json(p+"/manifest").select("snapshot").as[String].head())
      val Array(am,bm)=Array(past,valid).map(p=>s.read.json(p+"/manifest").head())
      require(am.getAs[Long]("cut")==50 && bm.getAs[Long]("cut")==80 &&
        am.getAs[Long]("end")<=bm.getAs[Long]("start") && am.getAs[String]("clean")==bm.getAs[String]("clean") &&
        am.getAs[Long]("pct")==bm.getAs[Long]("pct"))
      def labels(p:String)=s.read.parquet(p+"/labels").select($"userId".as("uid"),$"movieId".as("id"),$"rating")
      val users=s.read.parquet(valid+"/profiles").select($"userId".as("uid"))
      val future=labels(valid).join(users,Seq("uid"))
      val truth=future.where("rating>=4").groupBy("uid").agg(collect_set("id"))
        .as[(Int,Array[Int])].collect().map{case(u,ids)=>u->ids.toSet}.toMap
      println(s"AUDIT out=$out input=$early,$now users=${users.count()} active=${future.select("uid").distinct.count()} eligible=${truth.size} positives=${truth.valuesIterator.map(_.size).sum}")
      val active=labels(past)
      val train=s.read.parquet(early+"/union").join(active.select("uid"),Seq("uid"),"left_semi")
        .join(active,Seq("uid","id"),"left_outer")
        .withColumn("label",expr("if(rating>=4,1D,0D)"))
        .withColumn("ri",expr("if(i>0,1D/(60+i),0D)"))
        .withColumn("ra",expr("if(a>0,1D/(60+a),0D)"))
        .withColumn("rt",expr("if(t>0,1D/(60+t),0D)"))
        .select("rating","label","logSupport","quality","matchScore","activity","ri","ra","rt").cache()
      val names=Array("logSupport","quality","matchScore","activity","ri","ra","rt")
      val models=(for(explicit<-List(true,false);source<-List(false,true)) yield {
        val rows=if(explicit) train.where("rating>=4 or rating<=2.5") else train
        val fields=if(source) names else names.take(4)
        val data=new VectorAssembler().setInputCols(fields).setOutputCol("features").transform(rows)
        val name=(if(explicit)"LR" else "Event")+(if(source)"Source" else "")
        val lr=new LogisticRegression().setRegParam(0.05).setMaxIter(60).fit(data)
        println(s"AUDIT model=$name counts=${rows.groupBy("label").count().collect().mkString} weights=${lr.coefficients} bias=${lr.intercept}")
        name->(lr.coefficients.toArray,lr.intercept)
      }).toMap
      train.unpersist()
      val pop=s.read.parquet(valid+"/train").groupBy("movieId").count().orderBy(desc("count"),asc("movieId"))
        .select("movieId").as[Int].collect()
      val seen=s.read.parquet(valid+"/train").join(future.select($"uid".as("userId")),Seq("userId"),"left_semi")
        .groupBy("userId").agg(collect_set("movieId")).as[(Int,Array[Int])].rdd
      val targets=s.sparkContext.broadcast(truth)
      val rows=s.read.parquet(now+"/union").as[Entry].rdd.filter(e=>targets.value.contains(e.uid)).groupBy(_.uid,64)
      val metrics=rows.join(seen).flatMap{case(uid,(items,history))=>
        val y=targets.value(uid)
        val xs=items.toList.sortBy(e=>(-e.rrf,e.id))
        val old=history.toSet
        require(xs.forall(e=> !old(e.id)) && xs.map(_.id).distinct.size==xs.size)
        val item=xs.filter(_.i>0).sortBy(_.i)
        val ref=item.take(10).map(_.id).filter(y).toSet
        def measure(name:String,ids:List[Int]):Result={
          val h=ids.count(y)
          Result(uid,name,Ranking.ndcg(ids,y).get,h.toDouble/y.size,h,ids.count(ref),ids.size,y.size,ids.take(10))
        }
        def rank(pool:List[Entry],key:String)={
          val (w,b)=models(key)
          pool.map{e=>
            val v=features(e)
            val z=w.indices.foldLeft(b)((a,j)=>a+w(j)*v(j))
            Candidate(e,1.0/(1.0+math.exp(-z)))
          }.sortBy(x=>(-x.probability,x.e.id))
        }
        val pool=xs.take(100)
        val lr=rank(pool,"LR")
        def drop(k:Int)=xs.map{e=>
          val v=List(e.a,e.i,e.t).zipWithIndex.collect{case(r,j) if r>0 && j!=k=>1.0/(60+r)}.sum
          (e.id,v)
        }.filter(_._2>0).sortBy(p=>(-p._2,p._1)).map(_._1)
        val sets=List(
          "Hot"->pop.iterator.filterNot(old).take(10).toList,
          "I"->item.take(10).map(_.id),"I100"->item.take(100).map(_.id),"I200"->item.map(_.id),
          "Union"->xs.map(_.id),"R500"->xs.take(500).map(_.id),"R200"->xs.take(200).map(_.id),
          "R100"->pool.map(_.id),"R"->xs.take(10).map(_.id),
          "NoALS"->drop(0).take(10),"NoType"->drop(2).take(10),
          "PoolI"->pool.filter(_.i>0).sortBy(_.i).take(10).map(_.id),
          "IonlyLR"->rank(item.take(100),"LR").take(10).map(_.e.id),
          "LR500"->rank(xs.take(500),"LR").take(10).map(_.e.id),
          "MMR"->Rank.mmr(lr,0.5).map(_._1.e.id)
        )++models.keys.toList.map(k=>k->rank(pool,k).take(10).map(_.e.id))
        sets.map{case(k,ids)=>measure(k,ids)}
      }.persist(StorageLevel.MEMORY_AND_DISK)
      metrics.toDS().write.parquet(out+"/paired")
      val by=metrics.collect().groupBy(_.method).map{case(k,v)=>k->v.sortBy(_.uid)}
      val ids=truth.keys.toArray.sorted
      by.toSeq.sortBy(_._1).foreach{case(k,v)=>
        require(v.map(_.uid).sameElements(ids))
        println(f"RESULT $k n=${v.map(_.n).sum/v.length}%.7f recall=${v.map(_.r).sum/v.length}%.7f hits=${v.map(_.hits).sum} kept=${v.map(_.keep).sum} any=${v.count(_.hits>0)} slots=${v.map(_.slots).sum}")
      }
      def paired(a:String,b:String):Unit={
        val d=by(a).zip(by(b)).map{case(x,y)=>x.n-y.n}
        val rng=new java.util.Random(42L)
        val res=Array.fill(2000){
          var i=0;var sum=0.0
          while(i<d.length){sum+=d(rng.nextInt(d.length));i+=1}
          sum/d.length
        }.sorted
        println(f"PAIR $a-$b delta=${d.sum/d.length}%.7f lo=${res(49)}%.7f hi=${res(1949)}%.7f win=${d.count(_>0)} loss=${d.count(_<0)}")
      }
      List("Hot","R","PoolI","LR","MMR","LRSource","Event","EventSource","IonlyLR","NoType","NoALS").foreach(paired(_,"I"))
      List("LRSource","Event","EventSource","LR500","MMR","R").foreach(paired(_,"LR"))
      paired("EventSource","Event")
      paired("EventSource","LRSource")
      println(s"PASS fusion=$out")
    } finally s.stop()
  }
}
