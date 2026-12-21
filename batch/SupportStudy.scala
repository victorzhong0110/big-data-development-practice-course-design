package movies

import org.apache.spark.ml.recommendation.{ALS,ALSModel}
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

/** Fix users, history, labels and (in the common arm) the eligible movie set. */
object SupportStudy {
  case class Result(uid:Int, pct:Int, reg:Double, scope:String, method:String,
    positives:Int, hits:Int, ndcg:Double, recall:Double, thin:Int, above:Int, items:Seq[Int])
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("movies-support").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val snap=args(0)+"/snap/"+args(1)
      val meta=s.read.json(snap+"/manifest").head()
      require(meta.getAs[Long]("cut")==80 && meta.getAs[Long]("pct")==1)
      val root=meta.getAs[String]("clean")
      val t=meta.getAs[Long]("start")
      val original=s.read.parquet(snap+"/train")
      val common=original.select("movieId").distinct().as[Int].collect().toSet
      val past=original.groupBy("userId").agg(collect_set("movieId").as("past"))
      val truth=s.read.parquet(snap+"/labels").where("rating>=4")
        .groupBy("userId").agg(collect_set("movieId").as("gt"))
      val cohort=past.join(truth,Seq("userId")).cache()
      val n=cohort.count()
      val out=args(0)+"/study/"+s.sparkContext.applicationId
      println(s"AUDIT output=$out fixedUsers=$n")
      for(config<-args.drop(2)){
        val Array(a,b)=config.split(":")
        val pct=a.toInt
        val reg=b.toDouble
        require(pct>=1 && pct<=100)
        val train=(if(pct==1) original else s.read.parquet(root+"/ratings")
          .where($"bucket"<pct && $"timestamp"<t)
          .groupBy("userId","movieId").agg(max_by($"rating",$"timestamp").as("rating"))).cache()
        val users=train.select("userId").distinct().count()
        val support=train.groupBy("movieId").count().as[(Int,Long)].collect().toMap
        val rows=support.values.sum
        val restricted=support.filter(k=>common(k._1))
        require(restricted.size==common.size && support.size<=100000)
        println(s"AUDIT pct=$pct reg=$reg rows=$rows users=$users catalog=${support.size} density=${rows.toDouble/users/support.size} commonMean=${restricted.values.sum.toDouble/common.size} commonThin=${restricted.values.count(_<=5)}")
        val model=new ALS().setUserCol("userId").setItemCol("movieId").setRatingCol("rating")
          .setNumUserBlocks(4).setNumItemBlocks(4).setRank(16).setMaxIter(10)
          .setRegParam(reg).setSeed(42L).fit(train)
        val items=model.itemFactors.as[(Int,Array[Float])].collect()
        val vectors=model.userFactors.withColumnRenamed("id","userId")
          .join(cohort,Seq("userId")).select("userId","features","past","gt")
          .as[(Int,Array[Float],Array[Int],Array[Int])].collect()
        require(vectors.length==n && items.length==support.size)
        val result=vectors.toSeq.flatMap{case(uid,u,h,g)=>
          val seen=h.toSet
          val gt=g.toSet
          val scores=items.iterator.filterNot(i=>seen(i._1)).map{case(id,v)=>
            (id,Ranking.dot(u,v),support(id).toDouble)
          }.toArray
          Seq("common","expanded").flatMap{scope=>
            val pool=if(scope=="common") scores.filter(x=>common(x._1)) else scores
            def rank(method:String,f:(Double,Double)=>Double):Result={
              val top=pool.sortBy{case(id,score,k)=>(-f(score,k),id)}.take(10)
              val ids=top.map(_._1).toList
              val hits=ids.count(gt)
              Result(uid,pct,reg,scope,method,gt.size,hits,Ranking.ndcg(ids,gt).get,
                hits.toDouble/gt.size,top.count(_._3<=5),top.count(_._2>5),ids)
            }
            Seq(rank("popular",(_,k)=>k),rank("als",(x,_)=>x),
              rank("support10",(x,k)=>if(k>=10)x else Double.NegativeInfinity),
              rank("shrink20",(x,k)=>3.5+(x-3.5)*k/(k+20)))
          }
        }
        result.toDF().write.parquet(s"$out/$pct-$reg")
        result.groupBy(r=>(r.scope,r.method)).toSeq.sortBy(_._1).foreach{case((scope,m),rs)=>
          val avg=rs.map(_.ndcg).sum/rs.size
          val rec=rs.map(_.recall).sum/rs.size
          println(f"AUDIT $pct $reg $scope $m ndcg=$avg%.6f recall=$rec%.6f usersHit=${rs.count(_.hits>0)} thin=${rs.map(_.thin).sum} above=${rs.map(_.above).sum}")
        }
        train.unpersist(true)
        model.userFactors.unpersist(true);model.itemFactors.unpersist(true)
      }
      println("PASS fixed cohort "+out)
    } finally s.stop()
  }
}
