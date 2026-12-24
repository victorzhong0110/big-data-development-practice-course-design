package movies
import org.apache.spark.ml.recommendation.ALS
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

object ImplicitStudy {
  def main(args:Array[String]):Unit={
    val s=SparkSession.builder().appName("ImplicitStudy").getOrCreate()
    s.sparkContext.setLogLevel("WARN")
    import s.implicits._
    def estimator(seed:Long)=new ALS().setUserCol("userId").setItemCol("movieId")
      .setRatingCol("v").setImplicitPrefs(true).setAlpha(10).setRank(16)
      .setMaxIter(10).setRegParam(0.1).setSeed(seed).setNumUserBlocks(8).setNumItemBlocks(8)
    try {
      val small=Seq((1,1,1f),(1,2,-1f),(2,1,1f),(2,2,1f),(3,2,-1f)).toDF("userId","movieId","v")
      val probe=estimator(42).setRank(2).setNumUserBlocks(1).setNumItemBlocks(1).fit(small)
      val pred=probe.transform(small).select("userId","movieId","prediction").as[(Int,Int,Float)]
        .collect().map{case(u,m,v)=>(u,m)->v}.toMap
      println("PROBE "+pred)
      require(pred(1->1)>pred(1->2) && math.abs(pred(3->2))<1e-6)
      args.foreach{dir=>
        val rows=s.read.parquet(dir+"/train.parquet")
        for(signed<-Seq(false,true)){
          val train=rows.withColumn("v",when($"rating">=4,1f)
            .when($"rating"<=2.5 && lit(signed),-1f).otherwise(0f))
            .where("v!=0").select("userId","movieId","v")
            .repartition(48,col("userId")).sortWithinPartitions("userId","movieId").cache()
          val variant=if(signed)"Signed" else "Implicit"
          println(s"START $dir $variant rows=${train.count()}")
          val seed=argsSeed
          val model=estimator(seed).fit(train)
          model.userFactors.write.parquet(s"$dir/$variant$seed-users")
          model.itemFactors.write.parquet(s"$dir/$variant$seed-items")
          train.unpersist(true)
          model.userFactors.unpersist(true)
          model.itemFactors.unpersist(true)
          println(s"PASS $dir $variant $seed")
        }
      }
    }finally s.stop()
  }
  def argsSeed:Long=sys.env.getOrElse("ALS_SEED","42").toLong
}
