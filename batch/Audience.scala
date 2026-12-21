package movies
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import org.apache.spark.sql.expressions.Window

/** Descriptive only. All windows end before the validation cutoff. */
object Audience {
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("movies-audience").getOrCreate()
    s.sparkContext.setLogLevel("WARN")
    import s.implicits._
    s.sparkContext.addSparkListener(new RunAudit)
    try {
      val root=args(0)+"/clean/"+args(1)
      val out=args(0)+"/audience/"+s.sparkContext.applicationId
      val end=s.read.parquet(root+"/cuts").where("cut=80").select("ts").as[Long].head()
      val r=s.read.parquet(root+"/ratings").where($"timestamp"<end)
      val users=r.groupBy("userId").agg(min("timestamp").as("first"))
      val films=s.read.parquet(root+"/movies")
        .withColumn("yr",expr("try_cast(regexp_extract(trim(title), '[(]([0-9]{4})[)]$', 1) as int)"))
      val logs=r.where($"timestamp">=end-3*365*86400L)
        .join(broadcast(films.select("movieId","yr","genres")),Seq("movieId"))
        .withColumn("win",floor((lit(end-1)-$"timestamp")/(365*86400)).cast("int"))
        .withColumn("age",year(timestamp_seconds($"timestamp"))-$"yr")
      val g=logs.groupBy("win","userId").agg(count("*").as("n"),
        sum(when($"age">=0,1).otherwise(0)).as("known"),
        sum(when($"age".between(0,2),1).otherwise(0)).as("newer"),
        sum(when($"age">=20,1).otherwise(0)).as("older"),
        avg(when(array_contains(split($"genres","[|]"),"Drama"),1.0).otherwise(0.0)).as("drama"))
        .join(users,Seq("userId"))
        .withColumn("newUser",$"first">=lit(end)-($"win"+1)*31536000L)
        .withColumn("recent",expr("try_divide(newer,known)"))
        .withColumn("segment",when($"known"<5,"limited")
          .when($"recent">=0.5,"recent").when($"older"*2 >= $"known","classic").otherwise("mixed"))
        .withColumn("windows",count("*").over(Window.partitionBy("userId"))).cache()
      g.write.parquet(out+"/groups")
      val aggs=Seq(count("*").as("active"),sum("n").as("ratings"),sum("known").as("dated"),
        sum($"newUser".cast("long")).as("firstSeen"),avg("recent").as("macroRecent"),
        (sum("newer")/sum("known")).as("eventRecent"),avg("drama").as("macroDrama"))
      for((name,base)<-Seq("all"->g,"panel"->g.where("windows=3"))){
        val result=base.groupBy("win").agg(aggs.head,aggs.tail:_*).orderBy(desc("win"))
        result.collect().foreach(r=>println(s"AUDIT $name $r"))
      }
      g.groupBy("win","segment").count().orderBy("win","segment").collect().foreach(r=>println(s"AUDIT segment $r"))
      println(s"PASS audience=$out end=$end")
    } finally s.stop()
  }
}
