package movies

import java.nio.file.{Files,Paths,StandardCopyOption}
import java.sql.DriverManager
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._

object Publish {
  def main(args:Array[String]):Unit = {
    val s=SparkSession.builder().appName("movies-release").getOrCreate()
    import s.implicits._
    s.sparkContext.setLogLevel("WARN")
    s.sparkContext.addSparkListener(new RunAudit)
    val run=if(args.length>3) args(3) else args(1)
    require(run.matches("local-[0-9]+|[a-zA-Z0-9_-]+"))
    val dir=Paths.get(args(2))
    Files.createDirectories(dir)
    val tmp=Files.createTempFile(dir,run,".partial")
    val out=args(0)+"/baseline/"+args(1)
    Class.forName("org.sqlite.JDBC")
    val db=DriverManager.getConnection("jdbc:sqlite:"+tmp)
    try {
      val snap=s.read.json(out+"/manifest").select("snapshot").as[String].head()
      val meta=s.read.json(snap+"/manifest").head()
      val train=s.read.parquet(snap+"/train")
      val catalog=s.read.parquet(snap+"/catalog")
      val lists=s.read.parquet(out+"/als").unionByName(s.read.parquet(out+"/popular"))
      val stmt=db.createStatement()
      db.setAutoCommit(false)
      stmt.execute("create table info(run text, pct integer, cut integer, boundary integer)")
      stmt.execute(s"insert into info values('$run',${meta.getAs[Long]("pct")},${meta.getAs[Long]("cut")},${meta.getAs[Long]("start")})")
      stmt.execute("create table films(id integer primary key,title text,genres text,n integer)")
      stmt.execute("create table seen(uid integer,id integer,score real,ts integer,primary key(uid,id))")
      stmt.execute("create table rec(uid integer,kind text,pos integer,id integer,score real,primary key(uid,kind,pos),unique(uid,kind,id))")
      def insert(table:String,frame:org.apache.spark.sql.DataFrame):Unit={
        val q=db.prepareStatement(s"insert into $table values("+frame.columns.map(_=>"?").mkString(",")+")")
        val rows=frame.toLocalIterator()
        var n=0
        while(rows.hasNext){
          val r=rows.next()
          r.toSeq.zipWithIndex.foreach{case(v,i)=>q.setObject(i+1,v)}
          q.addBatch();n+=1
          if(n%2000==0) q.executeBatch()
        }
        q.executeBatch();q.close()
        println(s"AUDIT $table rows=$n")
      }
      insert("films",catalog.join(train.groupBy("movieId").count(),Seq("movieId"))
        .select("movieId","title","genres","count"))
      insert("seen",train.select("userId","movieId","rating","timestamp"))
      insert("rec",lists.selectExpr("uid","kind","scores","posexplode(ids) as (pos,id)")
        .selectExpr("uid","kind","pos+1","id","scores[pos]"))
      def scalar(sql:String):Long={
        val r=stmt.executeQuery(sql); require(r.next()); val n=r.getLong(1); r.close();n
      }
      require(scalar("select count(*) from rec join seen using(uid,id)")==0)
      require(scalar("select count(*) from rec left join films using(id) where title is null")==0)
      val served=scalar("select count(distinct uid) from seen")
      require(served>0 && scalar("select count(*) from rec")==20*served+10)
      require(scalar("select count(*) from (select uid,kind from rec group by uid,kind having count(*)<>10)")==0)
      for(kind<-Seq("als","popular")){
        require(scalar(s"select count(*) from (select distinct uid from seen except select uid from rec where kind='$kind')")==0)
      }
      val sample=lists.where("kind='als'").orderBy("uid").as[Baseline.ListRow].head()
      val r=stmt.executeQuery(s"select id from rec where uid=${sample.uid} and kind='als' order by pos")
      sample.ids.foreach(i=>require(r.next() && r.getInt(1)==i));r.close()
      println("AUDIT ALS supporting ratings="+scalar("select count(*) from rec join films using(id) where kind='als' and n<=5"))
      if(args.length>3){
        val ranked=args(0)+"/rank/"+run
        val info=s.read.json(ranked+"/manifest").head()
        val recall=info.getAs[String]("recall")
        require(info.getAs[String]("snapshot")==snap && s.read.json(recall+"/manifest").head().getAs[String]("baseline")==out)
        val lambda=info.getAs[Double]("lambda")
        stmt.execute("create table pool(uid integer,id integer,ar integer,ir integer,tr integer,rr integer,lr integer,pos integer,p real,penalty real,primary key(uid,id))")
        stmt.execute("create table weights(value real)")
        stmt.execute(s"insert into weights values($lambda)")
        val trace=s.read.parquet(ranked+"/trace").where("rrfRank<=100")
        val probs=s.read.json(ranked+"/params")
        val w=probs.head().getAs[scala.collection.Seq[Double]]("weights")
        val bias=probs.head().getAs[Double]("bias")
        require(w.size==4)
        stmt.execute("create table params(bias real,support real,quality real,affinity real,activity real)")
        stmt.execute(s"insert into params values($bias,${w.mkString(",")})")
        val frame=trace.join(s.read.parquet(recall+"/union"),Seq("uid","id"))
        val z=lit(bias)+$"logSupport"*w(0)+$"quality"*w(1)+$"matchScore"*w(2)+$"activity"*w(3)
        insert("pool",frame.select($"uid",$"id",$"a",$"i",$"t",$"rrfRank",$"lrRank",$"finalRank",lit(1)/(lit(1)+exp(-z)),$"penalty"))
        require(scalar("select count(*) from pool where pos>0")==served*10)
        require(scalar("select count(*) from pool join seen using(uid,id)")==0)
        stmt.execute("create table factors(id integer primary key, vec text)")
        stmt.execute("create table people(id integer primary key, vec text)")
        val m=org.apache.spark.ml.recommendation.ALSModel.load(out+"/model")
        insert("factors",m.itemFactors.select($"id",concat_ws(",", $"features".cast("array<string>"))))
        insert("people",m.userFactors.select($"id",concat_ws(",", $"features".cast("array<string>"))))
        stmt.execute("create table related(src integer,dst integer,v real,primary key(src,dst))")
        insert("related",s.read.parquet(recall+"/neighbors").selectExpr("movieId","explode(neighbors) as x").selectExpr("movieId","x._1","x._2"))
        stmt.execute("create index rank_pos on pool(uid,pos)")
        println(s"AUDIT lambda=$lambda served=$served")
      }
      db.commit();db.close()
      Files.move(tmp,dir.resolve(run+".sqlite"),StandardCopyOption.ATOMIC_MOVE)
      println(s"PASS release=$run users=$served sample=${sample.uid}")
    } finally {
      if(!db.isClosed) db.close()
      Files.deleteIfExists(tmp);s.stop()
    }
  }
}
