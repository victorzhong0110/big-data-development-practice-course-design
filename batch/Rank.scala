package movies

import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import org.apache.spark.ml.classification.LogisticRegression
import org.apache.spark.ml.feature.VectorAssembler
import org.apache.spark.ml.functions.vector_to_array
import movies.Recall.Entry

object Rank extends Serializable {
  case class Candidate(e:Entry, probability:Double)
  case class Trace(uid:Int,id:Int,rrfRank:Int,lrRank:Int,finalRank:Int,penalty:Double)
  case class Score(uid:Int,method:String,eligible:Boolean,ndcg:Double,recall:Double,
    hits:Int,diversity:Double,tail:Double,calibration:Double,ids:Seq[Int])
  def similarity(x:Seq[String],y:Seq[String]):Double={
    val union=x.toSet++y
    if(union.isEmpty) 0.0 else x.toSet.intersect(y.toSet).size.toDouble/union.size
  }
  def mmr(xs:List[Candidate],lambda:Double):List[(Candidate,Double)]={
    val hi=xs.head.probability
    val lo=xs.last.probability
    var left=xs
    var selected=List.empty[(Candidate,Double)]
    while(selected.size<10 && left.nonEmpty){
      val options=left.map{x=>
        val rel=if(hi>lo)(x.probability-lo)/(hi-lo) else 0.0
        val penalty=selected.iterator.map(y=>similarity(x.e.genres,y._1.e.genres)).maxOption.getOrElse(0.0)
        (x,penalty,lambda*rel-(1-lambda)*penalty)
      }
      val win=options.maxBy(_._3)
      selected=selected :+ (win._1,win._2)
      left=left.filterNot(_.e.id==win._1.e.id)
    }
    selected
  }
  def dist(gs:Seq[Seq[String]]):Map[String,Double]={
    val entries=gs.filter(_.nonEmpty)
    entries.flatMap(g=>g.map(_ -> (1.0/g.size/entries.size))).groupMapReduce(_._1)(_._2)(_+_)
  }
  def js(a:Map[String,Double],b:Map[String,Double]):Double={
    if(a.isEmpty || b.isEmpty) return -1.0
    def part(x:Double,y:Double)=if(x==0) 0.0 else x*math.log(2*x/(x+y))/math.log(2)
    (a.keySet++b.keySet).iterator.map{k=>
      val x=a.getOrElse(k,0.0);val y=b.getOrElse(k,0.0)
      (part(x,y)+part(y,x))/2
    }.sum
  }
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("movies-rank").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    val out=args(0)+"/rank/"+s.sparkContext.applicationId
    val features=Array("logSupport","quality","matchScore","activity")
    val vector=new VectorAssembler().setInputCols(features).setOutputCol("features")
    def snap(r:String)=s.read.json(r+"/manifest").select("snapshot").as[String].head()
    try{
      val early=args(0)+"/recall/"+args(1)
      val now=args(0)+"/recall/"+args(2)
      val valid=snap(now)
      val am=s.read.json(snap(early)+"/manifest").head()
      val bm=s.read.json(valid+"/manifest").head()
      require(am.getAs[Long]("end")<=bm.getAs[Long]("start") && am.getAs[String]("clean")==bm.getAs[String]("clean"))
      def labels(p:String)=s.read.parquet(p+"/labels").select($"userId".as("uid"),$"movieId".as("id"),$"rating")
      val examples=vector.transform(s.read.parquet(early+"/union")
        .join(labels(snap(early)),Seq("uid","id")).where("rating>=4 or rating<=2.5")
        .withColumn("label",expr("cast(rating>=4 as double)"))).cache()
      val counts=examples.groupBy("label").count().collect()
      println(s"AUDIT out=$out training=${counts.mkString}")
      val raw=vector.transform(s.read.parquet(now+"/union"))
      val scored=if(counts.length==2){
        val lr=new LogisticRegression().setMaxIter(60).setRegParam(0.05).fit(examples)
        lr.write.save(out+"/lr")
        Seq((features.toSeq,lr.coefficients.toArray.toSeq,lr.intercept)).toDF("names","weights","bias").write.json(out+"/params")
        println(s"AUDIT coefficients=${lr.coefficients} intercept=${lr.intercept}")
        lr.transform(raw).withColumn("p",vector_to_array($"probability")(1))
      } else raw.withColumn("p",$"rrf")
      val rows=scored.select(struct(s.read.parquet(now+"/union").columns.map(col):_*).as("e"),$"p".as("probability")).as[Candidate]
      val train=s.read.parquet(valid+"/train")
      val catalog=s.read.parquet(valid+"/catalog")
      val pop=train.groupBy("movieId").count().orderBy(desc("count"),asc("movieId")).select("movieId").as[Int].collect()
      val head=pop.take(math.ceil(pop.length*0.2).toInt).toSet
      val profiles=train.where("rating>=4").join(catalog,Seq("movieId")).select("userId","genres")
        .as[(Int,String)].rdd.mapValues(g=>Recall.types(g).toList).groupByKey().mapValues(x=>dist(x.toList)).collectAsMap().toMap
      val positives=labels(valid).where("rating>=4").groupBy("uid").agg(collect_set("id"))
        .as[(Int,Array[Int])].collect().map{case(u,ids)=>u->ids.toSet}.toMap
      val grouped=rows.rdd.groupBy(_.e.uid,16).mapValues(_.toList.sortBy(x=>(-x.e.rrf,x.e.id))).cache()
      def rerank(xs:List[Candidate])=xs.sortBy(x=>(-x.probability,x.e.id))
      def evaluate(uid:Int,key:String,list:List[Candidate]):Score={
        val truth=positives.getOrElse(uid,Set.empty[Int])
        val ids=list.map(_.e.id)
        require(ids.distinct.size==ids.size)
        val hits=ids.count(truth)
        val top=list.take(10).map(_.e.genres)
        val pairs=top.indices.flatMap(i=>(0 until i).map(j=>1-similarity(top(i),top(j))))
        Score(uid,key,truth.nonEmpty,Ranking.ndcg(ids,truth).getOrElse(0.0),
          hits.toDouble/truth.size.max(1),hits,pairs.sum/pairs.size.max(1),
          list.take(10).count(x=> !head(x.e.id)).toDouble/list.size.min(10).max(1),
          js(profiles.getOrElse(uid,Map.empty),dist(top)),ids)
      }
      val metrics=grouped.flatMap{case(uid,xs)=>
        val first=xs.take(500)
        val pool=rerank(first.take(100))
        val round=xs.sortBy(_.e.turn)
        def drop(k:Int)=xs.map{x=>
          val v=List(x.e.a,x.e.i,x.e.t).zipWithIndex.collect{case (r,j) if r>0 && j!=k=>1.0/(60+r)}.sum
          (x,v)
        }.filter(_._2>0).sortBy(p=>(-p._2,p._1.e.id)).take(500).map(_._1)
        val sets=List("A200"->xs.filter(_.e.a>0).sortBy(_.e.a),
          "I200"->xs.filter(_.e.i>0).sortBy(_.e.i),"T200"->xs.filter(_.e.t>0).sortBy(_.e.t),
          "noA"->drop(0),"noI"->drop(1),"noT"->drop(2),
          "round500"->round.take(500),"rrf500"->first,"rrf100"->first.take(100),
          "rrf10"->first.take(10),"round10"->round.take(10),"lr500to10"->rerank(first).take(10),
          "lr100to10"->pool.take(10))
        val diverse=List(0.5,0.75,1.0).map{v=>
          val chosen=mmr(pool,v).map(_._1)
          if(v==1.0) require(chosen==pool.take(10))
          ("mmr"+v)->chosen
        }
        (sets++diverse).map{case(k,l)=>evaluate(uid,k,l)}
      }.toDS().cache()
      metrics.write.parquet(out+"/metrics")
      val summary=metrics.groupBy("method").agg(count("*").as("users"),
        sum($"eligible".cast("int")).as("evaluated"),avg(when($"eligible",$"ndcg")).as("n"),
        avg(when($"eligible",$"recall")).as("r"),sum("hits").as("hits"),avg("diversity").as("d"),
        avg("tail"),avg(when($"calibration">=0,$"calibration"))).orderBy("method")
      summary.collect().foreach(r=>println(s"AUDIT metric $r"))
      val mm=summary.where("method like 'mmr%'").collect()
      val best=mm.map(_.getAs[Double]("n")).max
      val winner=mm.filter(_.getAs[Double]("n")>=best-0.005)
        .maxBy(r=>(r.getAs[Double]("d"),r.getString(0).drop(3).toDouble)).getString(0)
      val lambda=winner.drop(3).toDouble
      val trace=grouped.flatMap{case(uid,xs)=>
        val pool=rerank(xs.take(100))
        val lr=pool.zipWithIndex.map{case(x,k)=>x.e.id->(k+1)}.toMap
        val finalList=mmr(pool,lambda).zipWithIndex.map{case((x,p),k)=>x.e.id->(k+1,p)}.toMap
        xs.zipWithIndex.map{case(x,k)=>
          val (pos,penalty)=finalList.getOrElse(x.e.id,(0,0.0))
          Trace(uid,x.e.id,k+1,lr.getOrElse(x.e.id,0),pos,penalty)
        }
      }.toDS()
      trace.write.parquet(out+"/trace")
      val top=s.read.parquet(out+"/trace").where("finalRank>0")
      require(top.groupBy("uid").count().where("count!=10").isEmpty)
      require(top.join(train,$"uid"===$"userId" && $"id"===$"movieId").isEmpty)
      val finalRows=top.join(scored,Seq("uid","id")).cache()
      finalRows.write.parquet(out+"/top")
      finalRows.where("uid=70").orderBy("finalRank").select("id","a","i","t","rrfRank","lrRank","finalRank","penalty").take(2)
        .foreach(r=>println(s"AUDIT sample $r"))
      Seq((early,now,valid,lambda)).toDF("training","recall","snapshot","lambda").write.json(out+"/manifest")
      println(s"PASS rank=$out lambda=$lambda rows=${finalRows.count()}")
    }finally s.stop()
  }
}
