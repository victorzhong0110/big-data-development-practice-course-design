package movies

import org.apache.spark.ml.recommendation.{ALS,ALSModel}
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import scala.collection.mutable

object Recall {
  case class Entry(uid:Int,id:Int,a:Int,i:Int,t:Int,rrf:Double,turn:Int,
    logSupport:Double,quality:Double,matchScore:Double,activity:Double,genres:Seq[String])
  def types(g:String):Set[String]=g.split("[|]").toSet-""-"(no genres listed)"
  def cosine(a:Set[String],b:Set[String]):Double =
    if(a.isEmpty || b.isEmpty) 0.0 else a.intersect(b).size/math.sqrt(a.size.toDouble*b.size)
  def inner(u:Array[Float],v:Array[Float]):Double={
    var j=0; var z=0.0
    while(j<u.length){z+=u(j).toDouble*v(j);j+=1}
    z
  }
  def bounded(xs:Iterator[(Int,Double)],limit:Int):Array[(Int,Double)]={
    val q=mutable.PriorityQueue.empty[(Double,Int)]
    xs.foreach{case(id,v)=>
      if(q.size<limit || v > -q.head._1 || (v == -q.head._1 && id<q.head._2)){
        q.enqueue((-v,id))
        if(q.size>limit) q.dequeue()
      }
    }
    q.dequeueAll[(Double,Int)].reverseIterator.map{case(v,id)=>id -> -v}.toArray
  }
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("movies-recall").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val snap=args(0)+"/snap/"+args(1)
      val study=args(2)=="study"
      val out=args(0)+(if(study) "/study/" else "/recall/")+s.sparkContext.applicationId
      val base=if(study) out else args(0)+"/baseline/"+args(2)
      val train=s.read.parquet(snap+"/train").cache()
      if(study){
        println(s"AUDIT study=$out snapshot=$snap")
        println(s"AUDIT trainingRows=${train.count()}")
        s.sparkContext.setLogLevel("INFO")
        new ALS().setUserCol("userId").setItemCol("movieId").setRatingCol("rating")
          .setNumUserBlocks(4).setNumItemBlocks(4).setRank(16).setMaxIter(10).setRegParam(0.1).setSeed(42L)
          .fit(train.repartition(64,col("userId")).sortWithinPartitions("userId","movieId")).write.save(base+"/model")
        s.sparkContext.setLogLevel("WARN")
      } else {
        require(s.read.json(base+"/manifest").select("snapshot").as[String].head()==snap)
        require(s.read.json(snap+"/manifest").head().getAs[Long]("pct")==1)
      }
      require(cosine(Set("a","b"),Set("a","c"))==0.5 && types("(no genres listed)").isEmpty)
      val history=train.select("userId","movieId","rating").as[(Int,Int,Float)].rdd
        .map{case(u,m,r)=>(u,(m,r))}.groupByKey().mapValues(_.toArray.sortBy(_._1)).cache()
      val likes=history.mapValues(_.filter(_._2>=4).map(_._1)).collectAsMap().toMap
      val byUser=s.sparkContext.broadcast(likes)
      val size=likes.valuesIterator.map(_.length.toLong).toList
      val positive=train.where("rating>=4").groupBy("movieId").count().as[(Int,Long)].collect().toMap
      val freq=s.sparkContext.broadcast(positive)
      val posters=train.where("rating>=4").groupBy("movieId").agg(collect_set("userId"))
        .as[(Int,Array[Int])].rdd
      println(s"AUDIT likesPairs=${size.map(n=>n*(n-1)/2).sum} maxLikes=${size.max} hot=${positive.values.max}")
      // Dense counters per task, clear only touched IDs. No pair materialization.
      val width=positive.keys.max+1
      require(width>0 && width<=1000000)
      val near=posters.repartition(64).mapPartitions{it=>
        val counts=new Array[Int](width)
        val touched=new Array[Int](width)
        val lookup=byUser.value
        val f=freq.value
        it.map{case(m,users)=>
          var len=0
          users.foreach{u=>lookup(u).foreach{j=>
            if(j!=m){
              if(counts(j)==0){touched(len)=j;len+=1}
              counts(j)+=1
            }
          }}
          val best=bounded((0 until len).iterator.map{k=>
            val j=touched(k); val n=counts(j);counts(j)=0
            j->(n/math.sqrt(users.length.toDouble*f(j)))
          },100)
          require(best.forall(x=>x._1!=m && x._2>0 && x._2<=1))
          (m,best,len)
        }
      }.cache()
      val maxPartition=near.mapPartitions(it=>Iterator(it.size)).max()
      println(s"AUDIT neighbors=${near.map(_._2.length.toLong).sum()} before=${near.map(_._3.toLong).sum()} maxPartition=$maxPartition")
      near.map{case(m,a,_)=>m->a.toSeq}.toDF("movieId","neighbors").write.parquet(out+"/neighbors")
      val neighbors=s.sparkContext.broadcast(near.map(x=>x._1->x._2).collectAsMap().toMap)
      val stats=train.groupBy("movieId").agg(count("*"),avg("rating")).as[(Int,Long,Double)]
        .collect().map{case(m,n,v)=>m->(n,(n*v+35)/(n+10))}.toMap
      val groups=s.read.parquet(snap+"/catalog").select("movieId","genres").as[(Int,String)]
        .collect().map{case(m,g)=>m->types(g)}.toMap
      val model=ALSModel.load(base+"/model")
      val universe=s.sparkContext.broadcast(model.itemFactors.as[(Int,Array[Float])].collect().sortBy(_._1))
      val meta=s.sparkContext.broadcast((groups,stats))
      // Labels select query IDs only. No label information enters any score or model.
      val queries=if(study) model.userFactors.join(s.read.parquet(snap+"/labels").select($"userId".as("id")) ,Seq("id"),"left_semi") else model.userFactors
      val users=queries.as[(Int,Array[Float])].rdd
      val candidates=history.join(users).flatMap{case(uid,(events,u))=>
        val seen=events.map(_._1).toSet
        val (genres,support)=meta.value
        val profile=mutable.Map.empty[String,Double].withDefaultValue(0.0)
        val sim=mutable.Map.empty[Int,Double].withDefaultValue(0.0)
        byUser.value(uid).foreach{m=>
          val g=genres(m)
          g.toList.sorted.foreach(k=>profile(k)+=1.0/g.size)
          neighbors.value.get(m).foreach(_.foreach{case(id,v)=>if(!seen(id))sim(id)+=v})
        }
        val norm=math.sqrt(profile.valuesIterator.map(x=>x*x).sum)
        val memo=mutable.Map.empty[Set[String],Double]
        def affinity(id:Int):Double={
          val g=genres(id)
          memo.getOrElseUpdate(g,if(norm==0 || g.isEmpty) 0.0 else g.toList.sorted.map(profile).sum/(norm*math.sqrt(g.size)))
        }
        def top(xs:Iterator[(Int,Double)])=bounded(xs,200).map(_._1)
        val a=top(universe.value.iterator.filterNot(x=>seen(x._1)).map{case(m,v)=>m->inner(u,v)})
        val i=top(sim.iterator)
        val t=top(genres.keysIterator.filterNot(seen).map(m=>m->affinity(m)).filter(_._2>0))
        val ranks=List(a,i,t).map(xs=>xs.zipWithIndex.map(x=>x._1->(x._2+1)).toMap.withDefaultValue(0))
        val turns=(0 until 200).flatMap(k=>List(a,i,t).flatMap(_.lift(k))).distinct.zipWithIndex.toMap
        turns.iterator.map{case(m,k)=>
          require(!seen(m))
          val r=ranks.map(_(m))
          val (count,q)=support(m)
          Entry(uid,m,r.head,r(1),r(2),r.filter(_>0).map(x=>1.0/(60+x)).sum,k+1,
            math.log1p(count.toDouble),q,affinity(m),math.log1p(events.length.toDouble),genres(m).toList.sorted)
        }
      }
      candidates.toDS().write.parquet(out+"/union")
      Seq((snap,base)).toDF("snapshot","baseline").write.json(out+"/manifest")
      println(s"PASS recall=$out")
    } finally s.stop()
  }
}
