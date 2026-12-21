package movies

import org.apache.spark.sql.{DataFrame,SparkSession}
import org.apache.spark.sql.functions._
import org.apache.spark.storage.StorageLevel

object Prepare {
  def main(args:Array[String]):Unit = {
    val s = SparkSession.builder().appName("movies-clean").getOrCreate()
    s.sparkContext.setLogLevel("WARN")
    import s.implicits._
    val base=args(0)
    val out=base+"/clean/"+s.sparkContext.applicationId
    def csv(name:String,schema:String):DataFrame =
      s.read.schema(schema).option("header","true").option("escape","\"")
        .option("multiLine",name!="ratings").option("mode","FAILFAST")
        .csv(s"$base/raw/ml-32m/$name.csv")
    def write(d:DataFrame,name:String):Unit = d.write.parquet(out+"/"+name)
    try {
      println(s"AUDIT run=$out")
      val movies=csv("movies","movieId INT, title STRING, genres STRING").cache()
      val links=csv("links","movieId INT, imdbId STRING, tmdbId STRING").cache()
      val tags=csv("tags","userId INT, movieId INT, tag STRING, timestamp LONG").cache()
      for ((name,table) <- Seq("movies"->movies,"links"->links,"tags"->tags)){
        val n=table.count()
        val missing=table.join(broadcast(movies.select("movieId")),Seq("movieId"),"left_anti").count()
        println(s"AUDIT $name rows=$n orphan=$missing nulls="+table.columns.map(c=>c+":"+table.filter(col(c).isNull).count()).mkString(","))
        require(missing==0)
        if(name!="tags") require(n==87585 && table.select("movieId").distinct.count()==n)
        else require(n==2000072)
        write(table,name)
      }
      tags.unpersist(); links.unpersist()
      val raw=csv("ratings","userId INT, movieId INT, rating FLOAT, timestamp LONG")
        .persist(StorageLevel.MEMORY_AND_DISK)
      val n=raw.count()
      require(n==32000204L)
      val valid=coalesce(expr("userId > 0 AND movieId > 0 AND rating BETWEEN 0.5 AND 5 AND rating*2 = floor(rating*2) AND timestamp > 0"),lit(false))
      val bad=raw.filter(!valid)
      val invalid=bad.count()
      if(invalid>0) write(bad,"invalid")
      val keyed=raw.filter(valid).groupBy("userId","movieId","timestamp")
        .agg(min("rating").as("rating"),max("rating").as("high"),count(lit(1)).as("copies"))
        .persist(StorageLevel.MEMORY_AND_DISK)
      val conflicts=keyed.where("rating != high")
      val lost=conflicts.selectExpr("coalesce(sum(copies),0L)").as[Long].head()
      if(lost>0) write(conflicts,"conflicts")
      val clean=keyed.where("rating = high").drop("high","copies")
      val counted=clean.count()
      val dup=keyed.where("rating = high").selectExpr("sum(copies-1)").as[Long].head()
      require(n==counted+dup+lost+invalid)
      val orphans=clean.join(broadcast(movies.select("movieId")),Seq("movieId"),"left_anti").count()
      require(orphans==0)
      println(s"AUDIT raw=$n clean=$counted duplicate=$dup conflict=$lost invalid=$invalid orphan=$orphans")
      val users=clean.select("userId").distinct().withColumn("bucket",
        expr("cast(conv(substr(sha2(cast(userId as string),256),1,8),16,10) as bigint) % 100")).cache()
      require(users.count()==200948)
      val bucketed=clean.join(broadcast(users),Seq("userId"))
      bucketed.repartition(20,$"bucket").write.partitionBy("bucket").parquet(out+"/ratings")
      raw.unpersist()
      val times=clean.stat.approxQuantile("timestamp",Array(.5,.6,.7,.8,.9),0.0001).map(_.toLong)
      require(times.sliding(2).forall(p=>p.head<p.last))
      times.zipWithIndex.map{case (t,i)=>((i+5)*10,t)}.toSeq.toDF("cut","ts").write.parquet(out+"/cuts")
      println("AUDIT t50..90="+times.mkString(","))
      val stored=s.read.parquet(out+"/ratings")
      require(stored.count()==counted)
      println(s"PASS clean=$out S1="+stored.where("bucket < 1").count())
    } finally s.stop()
  }
}
