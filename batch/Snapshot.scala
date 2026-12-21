package movies

import org.apache.spark.sql.{DataFrame,SparkSession}
import org.apache.spark.sql.expressions.Window
import org.apache.spark.sql.functions._
import org.apache.spark.scheduler.{SparkListener,SparkListenerTaskEnd,SparkListenerApplicationEnd}

class RunAudit extends SparkListener {
  private var cpu, gc, read, written, spilled = 0L
  override def onTaskEnd(e:SparkListenerTaskEnd):Unit = Option(e.taskMetrics).foreach { m =>
    cpu += m.executorCpuTime
    gc += m.jvmGCTime
    read += m.shuffleReadMetrics.totalBytesRead
    written += m.shuffleWriteMetrics.bytesWritten
    spilled += m.diskBytesSpilled
  }
  override def onApplicationEnd(e:SparkListenerApplicationEnd):Unit =
    println(s"AUDIT taskCpuNs=$cpu taskGcMs=$gc shuffleRead=$read shuffleWrite=$written diskSpill=$spilled")
}

object Snapshot {
  def split(events:DataFrame,t:Long,end:Long):(DataFrame,DataFrame) = {
    val key=Seq("userId","movieId")
    val w=Window.partitionBy(key.map(col):_*)
    val history=events.where(col("timestamp") < t)
      .withColumn("rn",row_number().over(w.orderBy(desc("timestamp")))).where("rn=1").drop("rn")
    val labels=events.where(col("timestamp") >= t && col("timestamp") < end)
      .withColumn("rn",row_number().over(w.orderBy(asc("timestamp")))).where("rn=1").drop("rn")
      .join(history.select("userId","movieId"),key,"left_anti")
    (history,labels)
  }
  def main(args:Array[String]):Unit = {
    val s=SparkSession.builder().appName("movies-snapshot").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val example=Seq((1,1,2f,1L),(1,1,4f,2L),(1,1,5f,3L),(1,2,4f,3L),(1,2,1f,4L),(2,3,4f,5L))
        .toDF("userId","movieId","rating","timestamp")
      val (h,y)=split(example,3,5)
      require(h.count()==1 && h.head().getFloat(2)==4f)
      require(y.count()==1 && y.head().getAs[Int]("movieId")==2 && y.head().getAs[Float]("rating")==4f)
      val altered=example.union(example.withColumn("timestamp",lit(7L)))
      require(split(altered,3,5)._1.collect().sameElements(h.collect()))
      require(math.abs(Ranking.ndcg(Seq(3,1),Set(1,2)).get-0.3868528072)<1e-8)
      require(Ranking.ndcg(Nil,Set(1)).contains(0.0) && Ranking.ndcg(Nil,Set.empty).isEmpty)
      require(scala.util.Try(Ranking.ndcg(Seq(2,2),Set(1))).isFailure)
      println("PASS S0 boundary, first event, leakage, NDCG, empty, duplicate")
      val clean=args(0)+"/clean/"+args(1)
      val pct=args(2).toInt
      val cut=args(3).toInt
      require(Set(1,10,50,100)(pct) && Set(50,60,70,80,90)(cut))
      val cuts=s.read.parquet(clean+"/cuts").as[(Int,Long)].collect().toMap
      val t=cuts(cut)
      val end=cuts.getOrElse(cut+10,Long.MaxValue)
      val out=args(0)+"/snap/"+s.sparkContext.applicationId
      val events=s.read.parquet(clean+"/ratings").where($"bucket" < pct).drop("bucket")
      val (past,next)=split(events,t,end)
      val train=past.cache()
      val truth=next.cache()
      val users=train.select("userId").distinct()
      val items=train.select("movieId").distinct()
      val pos=truth.where("rating>=4").join(users,Seq("userId"))
      val reach=pos.join(items,Seq("movieId"))
      require(train.where($"timestamp">=t).isEmpty)
      train.write.parquet(out+"/train")
      truth.write.parquet(out+"/labels")
      train.groupBy("userId").agg(count("*").as("activity"),avg("rating").as("mean")).write.parquet(out+"/profiles")
      s.read.parquet(clean+"/movies").join(items,Seq("movieId")).write.parquet(out+"/catalog")
      Seq((clean,pct,cut,t,end)).toDF("clean","pct","cut","start","end").write.json(out+"/manifest")
      println(s"PASS snapshot=$out pct=$pct cut=$cut t=$t end=$end events=${events.count()} train=${train.count()} users=${users.count()} items=${items.count()} labels=${truth.count()} positives=${pos.count()} reachable=${reach.count()}")
    } finally s.stop()
  }
}
