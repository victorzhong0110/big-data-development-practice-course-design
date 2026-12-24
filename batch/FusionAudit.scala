package movies

import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

/** Diagnostics on frozen lists only. Blank slots and unrated items are distinct. */
object FusionAudit {
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("fusion-audit").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    try {
      val root=args(0)
      val run=root+"/fusion/"+args(1)
      val snap=root+"/snap/"+args(2)
      require(s.read.json(snap+"/manifest").head().getAs[Long]("cut")==80)
      val rows=s.read.parquet(run+"/paired").where($"method".isin("I","LR","R","EventSource","LRSource","Event","MMR","IonlyLR"))
      val y=s.read.parquet(snap+"/labels").select($"userId".as("uid"),$"movieId".as("id"),$"rating")
      val scores=rows.select($"method",$"uid",explode($"ids").as("id"))
        .join(y,Seq("uid","id"),"left")
        .groupBy("method").agg(count("*").as("slots"),count("rating").as("rated"),
          sum(when($"rating">=4,1).otherwise(0)).as("pos"),
          sum(when($"rating"<=2.5,1).otherwise(0)).as("neg"))
      val totals=rows.groupBy("method").agg(sum("hits").as("hits"),sum("slots").as("size"))
      println(s"AUDIT paired=$run snapshot=$snap")
      scores.join(totals,Seq("method")).orderBy("method").collect().foreach{r=>
        require(r.getAs[Long]("pos")==r.getAs[Long]("hits") && r.getAs[Long]("slots")==r.getAs[Long]("size"))
        println(s"RATED $r")
      }
      val profiles=s.read.parquet(snap+"/profiles").select($"userId".as("uid"),$"activity")
      val ref=rows.where("method='I'").select($"uid",$"n".as("base"))
      val groups=rows.join(profiles,Seq("uid")).join(ref,Seq("uid"))
        .withColumn("band",when($"activity"<=20,"a01-20").when($"activity"<=100,"b21-100")
          .when($"activity"<=500,"c101-500").otherwise("d501+"))
        .groupBy("band","method").agg(count("*"),avg("n"),avg($"n"-$"base"))
      groups.orderBy("band","method").collect().foreach(r=>println(s"BAND $r"))
      println("PASS audit")
    }finally s.stop()
  }
}
