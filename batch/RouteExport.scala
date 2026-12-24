package movies

import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

/** Narrow local handoff for the research ranker. Each snapshot is immutable. */
object RouteExport {
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("route-export").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val out=args(1)
      require(out.startsWith("file:/"))
      args.drop(2).foreach{run=>
        val study=args(0)+"/study/"+run
        val snap=s.read.json(study+"/manifest").select("snapshot").as[String].head()
        val m=s.read.json(snap+"/manifest").head()
        val k=m.getAs[Long]("cut").toInt
        val t=m.getAs[Long]("start")
        require(Set(50,60,70,80)(k) && m.getAs[Long]("pct")==100 &&
          m.getAs[String]("clean")==args(0)+"/clean/local-1797889213801")
        val dir=out+"/"+k
        val y=s.read.parquet(snap+"/labels").where("rating>=4")
          .select($"userId".as("uid"),$"movieId".as("id")).distinct.cache()
        val past=s.read.parquet(snap+"/train").select($"userId".as("uid"),$"movieId".as("id"),$"rating",$"timestamp")
        val h=past.join(y.select("uid"),Seq("uid"),"left_semi").cache()
        val u=h.groupBy("uid").agg(count("*").as("cnt"),avg("rating").as("mean"),
          stddev_pop("rating").as("sd"),avg(expr("if(rating>=4,1D,0D)")).as("likeRate"),
          ((lit(t)-max("timestamp"))/86400).as("idle"),
          ((max("timestamp")-min("timestamp"))/86400).as("span"),
          avg(when($"timestamp">=lit(t-90L*86400),1.0).otherwise(0.0)).as("recent"))
          .join(y.groupBy("uid").agg(count("*").as("truth")),Seq("uid")).cache()
        val raw=s.read.parquet(study+"/union").join(u.select("uid"),Seq("uid"),"left_semi")
        val c=raw.join(y.withColumn("hit",lit(1)),Seq("uid","id"),"left").na.fill(0,Seq("hit"))
          .select("uid","id","i","a","t","logSupport","quality","matchScore","hit").cache()
        require(c.join(h,Seq("uid","id")).isEmpty && c.select("uid").distinct.count()==u.count())
        u.coalesce(1).write.option("header",true).csv(dir+"/users")
        c.repartition(8,$"uid").sortWithinPartitions("uid","id").write.option("compression","gzip")
          .option("header",true).csv(dir+"/pool")
        println(s"PASS export=$dir study=$run snap=$snap start=$t end=${m.getAs[Long]("end")} users=${u.count()} rows=${c.count()}")
        s.catalog.clearCache()
      }
    } finally s.stop()
  }
}
