package movies

object Ranking {
  def dot(a: Array[Float], b: Array[Float]): Double = {
    require(a.length == b.length)
    a.indices.iterator.map(i => a(i).toDouble * b(i)).sum
  }
  def dcg(hits: Seq[Boolean]): Double =
    hits.zipWithIndex.collect { case (true, i) => math.log(2) / math.log(i + 2) }.sum
  def ndcg(ids: Seq[Int], truth: Set[Int]): Option[Double] = {
    require(ids.distinct.size == ids.size)
    if (truth.isEmpty) None
    else Some(dcg(ids.take(10).map(truth)) / dcg(Seq.fill(truth.size.min(10))(true)))
  }
}
