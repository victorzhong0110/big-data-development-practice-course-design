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
    val run=args(1)
    require(run.matches("local-[0-9]+|[a-zA-Z0-9_-]+"))
    val dir=Paths.get(args(2))
    Files.createDirectories(dir)
    val tmp=Files.createTempFile(dir,run,".partial")
    val out=args(0)+"/baseline/"+run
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
      db.commit();db.close()
      Files.move(tmp,dir.resolve(run+".sqlite"),StandardCopyOption.ATOMIC_MOVE)
      println(s"PASS release=$run users=$served sample=${sample.uid}")
    } finally {
      if(!db.isClosed) db.close()
      Files.deleteIfExists(tmp);s.stop()
    }
  }
}
