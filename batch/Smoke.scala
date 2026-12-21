package movies

import org.apache.spark.sql.SparkSession
import org.apache.spark.ml.recommendation.{ALS, ALSModel}

object Smoke {
  def main(args: Array[String]): Unit = {
    val spark = SparkSession.builder.appName("movies-smoke").getOrCreate()
    import spark.implicits._
    spark.sparkContext.setLogLevel("WARN")
    try {
      val dir = args.head + "/smoke/" + spark.sparkContext.applicationId
      val data = Seq((1,1,5f),(1,2,1f),(2,1,4f),(2,3,4f),(3,2,5f),(3,3,2f))
        .toDF("user","item","rating").repartition(3)
      data.write.parquet(dir + "/ratings")
      val input = spark.read.parquet(dir + "/ratings")
      val totals = input.groupBy("user").sum("rating").as[(Int,Double)].collect().toMap
      require(totals == Map(1 -> 6.0, 2 -> 8.0, 3 -> 7.0))
      val model = new ALS().setRank(2).setMaxIter(3).setSeed(42L)
        .setNumUserBlocks(2).setNumItemBlocks(2).fit(input)
      model.write.save(dir + "/model")
      val loaded = ALSModel.load(dir + "/model")
      def predict(m: ALSModel) = m.transform(input).orderBy("user","item").select("prediction").as[Float].collect()
      val left = predict(model)
      val right = predict(loaded)
      require(left.length == 6 && left.sameElements(right) && right.forall(_.isFinite))
      val u = loaded.userFactors.where("id=1").select("features").as[Array[Float]].head()
      val v = loaded.itemFactors.where("id=1").select("features").as[Array[Float]].head()
      require(math.abs(Ranking.dot(u,v) - right.head) < 1e-5)
      println(s"PASS $dir spark=${spark.version} scala=${util.Properties.versionNumberString} rows=6 predictions=${right.mkString(",")}")
    } finally spark.stop()
  }
}
