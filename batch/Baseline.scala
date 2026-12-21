package movies

import org.apache.spark.ml.recommendation.{ALS,ALSModel}
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

object Baseline {
  case class ListRow(uid:Int, kind:String, ids:Seq[Int], scores:Seq[Double])
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("movies-baseline").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    val input=args(0)+"/snap/"+args(1)
    val out=args(0)+"/baseline/"+s.sparkContext.applicationId
    try {
      val train=s.read.parquet(input+"/train").cache()
      val pop=train.groupBy("movieId").count().orderBy(desc("count"),asc("movieId"))
        .as[(Int,Long)].collect()
      require(pop.nonEmpty && pop.length<=100000)
      val order=s.sparkContext.broadcast(pop)
      val history=train.groupBy("userId").agg(collect_set("movieId").as("seen")).cache()
      val hot=history.as[(Int,Array[Int])].map{case(uid,seen)=>
        val past=seen.toSet
        val a=order.value.iterator.filterNot(x=>past(x._1)).take(10).toList
        ListRow(uid,"popular",a.map(_._1),a.map(_._2.toDouble))
      }
      val cold=Seq(ListRow(0,"popular",pop.take(10).map(_._1).toList,pop.take(10).map(_._2.toDouble).toList)).toDS()
      hot.union(cold).write.parquet(out+"/popular")
      val als=new ALS().setUserCol("userId").setItemCol("movieId").setRatingCol("rating")
        .setNumUserBlocks(4).setNumItemBlocks(4).setRank(16).setMaxIter(10).setRegParam(0.1).setSeed(42L)
      als.fit(train).write.save(out+"/model")
      val model=ALSModel.load(out+"/model")
      val factors=s.sparkContext.broadcast(model.itemFactors.as[(Int,Array[Float])].collect())
      val users=model.userFactors.withColumnRenamed("id","userId").join(history,Seq("userId"))
        .select("userId","features","seen").as[(Int,Array[Float],Array[Int])]
      val recs=users.map{case(uid,u,seen)=>
        val past=seen.toSet
        val heap=scala.collection.mutable.PriorityQueue.empty[(Double,Int)]
        factors.value.foreach{case(mid,v)=>
          if(!past(mid)){
            var j=0; var score=0.0
            while(j<u.length){score+=u(j).toDouble*v(j);j+=1}
            if(heap.size<10 || score > -heap.head._1 || (score == -heap.head._1 && mid<heap.head._2)){
              heap.enqueue((-score,mid))
              if(heap.size>10) heap.dequeue()
            }
          }
        }
        val a=heap.dequeueAll.reverse.toList
        ListRow(uid,"als",a.map(_._2),a.map(p => -p._1))
      }
      recs.write.parquet(out+"/als")
      val check=s.read.parquet(out+"/als").as[ListRow].take(10)
      val pairs=check.flatMap(r=>r.ids.zip(r.scores).map{case(id,score)=>(r.uid,id,score)}).toSeq
        .toDF("userId","movieId","dot")
      require(model.transform(pairs).where("abs(prediction-dot)>0.0001 or isnan(prediction)").isEmpty)
      val positives=s.read.parquet(input+"/labels").where("rating >= 4")
        .groupBy("userId").agg(collect_set("movieId").as("truth"))
      val served=history.count()
      for(kind<-Seq("popular","als")){
        val lists=s.read.parquet(out+"/"+kind).where("uid>0").cache()
        require(lists.count()==served)
        require(lists.join(history,$"uid"===$"userId").where("arrays_overlap(ids,seen) or size(ids) != size(array_distinct(ids))").isEmpty)
        val result=lists.join(positives,$"uid"===$"userId").select("ids","truth")
          .as[(Array[Int],Array[Int])].map{case(ids,gt)=>
            val relevant=gt.toSet
            val hits=ids.count(relevant)
            (Ranking.ndcg(ids.toList,relevant).get,hits.toDouble/gt.length,if(hits>0)1.0 else 0.0)
          }.toDF("ndcg","recall","hit")
        val stats=result.agg(count("*"),avg("ndcg"),avg("recall"),avg("hit")).head()
        println(s"AUDIT kind=$kind users=$served eval/ndcg/recall/hr=$stats")
      }
      Seq(input).toDF("snapshot").write.json(out+"/manifest")
      println(s"PASS baseline=$out pairs=${pairs.count()}")
    } finally s.stop()
  }
}
