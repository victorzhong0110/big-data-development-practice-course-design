import com.sun.net.httpserver.*;
import java.net.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.sql.*;
import java.util.*;
import java.time.*;
import java.util.stream.*;

public class Studio {
  record Film(int id,String title,Set<String> genre,int n,String lang,long since){}
  record Pick(Film film,double score,String source,String path){}
  static Map<Integer,Film> films=new TreeMap<>();
  static Map<Integer,double[]> vec=new TreeMap<>();
  static String dbUrl,sessionUrl;
  static double lambda;
  static String q(String v){
    return "\""+v.replace("\\","\\\\").replace("\"","\\\"").replaceAll("[\\x00-\\x1f]"," ")+"\"";
  }
  static String json(Film f){
    return "["+f.id+","+q(f.title)+","+q(String.join(" · ",f.genre))+","+f.n+","+q(f.lang)+","+f.since+"]";
  }
  static Set<String> types(String s){
    var g=new TreeSet<>(Arrays.asList(s.split("[|]")));g.remove("");g.remove("(no genres listed)");return g;
  }
  static double jaccard(Film a,Film b){
    long both=a.genre.stream().filter(b.genre::contains).count();
    return (double)both/Math.max(1,a.genre.size()+b.genre.size()-both);
  }
  static List<Pick> mmr(Collection<Pick> pool,double l){
    var xs=new ArrayList<>(pool);
    xs.sort(Comparator.comparingDouble(Pick::score).reversed().thenComparingInt(p->p.film.id));
    var top=new ArrayList<Pick>();
    if(xs.isEmpty())return top;
    double lo=xs.get(xs.size()-1).score, hi=xs.get(0).score;
    while(top.size()<10 && !xs.isEmpty()){
      double best=-2;int index=0;
      for(int i=0;i<xs.size();i++){
        var x=xs.get(i);
        double pen=0;
        for(var y:top)pen=Math.max(pen,jaccard(x.film,y.film));
        double score=l*(hi>lo?(x.score-lo)/(hi-lo):0)-(1-l)*pen;
        if(score>best){best=score;index=i;}
      }
      top.add(xs.remove(index));
    }
    return top;
  }
  static double[] parse(String str){return Arrays.stream(str.split(",")).mapToDouble(Double::parseDouble).toArray();}
  static double dot(double[] a,double[] b){double v=0;for(int j=0;j<a.length;j++)v+=a[j]*b[j];return v;}
  static String picks(List<Pick> rows){
    return rows.stream().map(p->"["+json(p.film)+","+p.score+","+q(p.source)+","+q(p.path)+"]").collect(Collectors.joining(",","[","]"));
  }
  static String rankPath(ResultSet r)throws Exception{
    return "ALS "+rank(r.getInt("ar"))+" · 邻居 "+rank(r.getInt("ir"))+" · 类型 "+rank(r.getInt("tr"))+
      " → 融合 #"+r.getInt("rr")+" → 精排 #"+r.getInt("lr")+" → 离线 "+rank(r.getInt("pos"));
  }
  static String rank(int k){return k==0?"—":"#"+k;}
  static void init(Connection db,Connection edits)throws Exception{
    try(var st=db.createStatement()){
      var r=st.executeQuery("select * from films");
      while(r.next()){
        int id=r.getInt(1);
        films.put(id,new Film(id,r.getString(2),types(r.getString(3)),r.getInt(4),"",0));
      }
      r=st.executeQuery("select * from factors");
      while(r.next())vec.put(r.getInt(1),parse(r.getString(2)));
      r=st.executeQuery("select value from weights");r.next();lambda=r.getDouble(1);
    }
    try(var st=edits.createStatement()){
      st.execute("create table if not exists catalog(id integer primary key,title text,genres text,lang text,since integer,unique(title,lang,since))");
      st.execute("create table if not exists votes(seq integer primary key,k text unique,uid integer,id integer,value integer)");
      st.execute("create index if not exists ix on votes(uid,seq)");
    }
  }
  static List<Film> additions(Connection edits)throws Exception{
    var result=new ArrayList<Film>();
    try(var st=edits.createStatement();var r=st.executeQuery("select id,title,genres,lang,since,(select count(*) from (select uid,id from votes v where value>0 and seq>coalesce((select max(b.seq) from votes b where b.uid=v.uid and b.value=0),0) group by uid,id) v where v.id=-catalog.id) from catalog order by since desc,id desc")){
      while(r.next())result.add(new Film(-r.getInt(1),r.getString(2),types(r.getString(3)),r.getInt(6),r.getString(4),r.getLong(5)));
    }
    return result;
  }
  static void require(boolean ok){if(!ok)throw new IllegalArgumentException();}
  static String feed(Connection db,Connection edits,int uid,String mode,double l,String lang)throws Exception{
    require(uid>=0 && l>=0 && l<=1 && Set.of("A","B","C").contains(mode));
    var recent=additions(edits);
    var all=new HashMap<>(films);
    long today=LocalDate.now(ZoneId.of("Asia/Taipei")).toEpochDay();
    for(var f:recent)if(f.since<=today)all.put(f.id,f);
    var votes=new LinkedHashMap<Integer,Integer>();
    var seen=new HashSet<Integer>();
    var taste=new TreeMap<String,Double>();
    var history=new ArrayList<Pick>();
    try(var st=db.createStatement();var aux=edits.createStatement()){
      var v=aux.executeQuery("select id,value from votes where uid="+uid+" order by seq");
      while(v.next()){
        if(v.getInt(2)==0)votes.clear();
        else if(all.containsKey(v.getInt(1)))votes.put(v.getInt(1),v.getInt(2));
      }
      var r=st.executeQuery("select id,score from seen where uid="+uid+" order by ts desc,id");
      while(r.next()){
        var f=films.get(r.getInt(1));seen.add(f.id);
        if(history.size()<12)history.add(new Pick(f,r.getDouble(2),"历史评分",""));
        if(r.getDouble(2)>=4)for(var g:f.genre)taste.merge(g,1.0/f.genre.size(),Double::sum);
      }
      require(uid==0||!seen.isEmpty());
      var delta=new HashMap<String,Double>();
      for(var e:votes.entrySet()){
        var f=all.get(e.getKey());
        for(var g:f.genre)delta.merge(g,(e.getValue()-3.0)/Math.max(1,f.genre.size()),Double::sum);
      }
      var pool=new HashMap<Integer,Pick>();
      var offline=new TreeMap<Integer,Pick>();
      r=st.executeQuery("select * from pool where uid="+uid);
      while(r.next()){
        var f=films.get(r.getInt("id"));
        var p=new Pick(f,r.getDouble("p"),"离线精排",rankPath(r));
        if(r.getInt("pos")>0)offline.put(r.getInt("pos"),p);
        if(!votes.containsKey(f.id))pool.put(f.id,new Pick(f,p.score+0.08*match(f,delta),"池内重排",p.path));
      }
      var als=new ArrayList<Pick>();
      r=st.executeQuery("select * from rec where uid="+uid+" and kind='als' order by pos");
      while(r.next())als.add(new Pick(films.get(r.getInt("id")),r.getDouble("score"),"ALS 内积","精确前十"));
      var exact=new ArrayList<Pick>();
      if(mode.equals("C") && uid!=0){
        r=st.executeQuery("select vec from people where id="+uid);require(r.next());
        var query=parse(r.getString(1));
        var scores=new ArrayList<Pick>();
        for(var e:vec.entrySet())if(!seen.contains(e.getKey())&&!votes.containsKey(e.getKey()))
          scores.add(new Pick(films.get(e.getKey()),dot(query,e.getValue()),"实时内积","固定历史向量"));
        scores.sort(Comparator.comparingDouble(Pick::score).reversed().thenComparingInt(x->x.film.id));
        exact.addAll(scores.stream().limit(10).toList());
        int k=0;
        for(var x:scores.stream().limit(100).toList()){
          k++;
          var prior=pool.get(x.film.id);
          double bonus=0.04*60/(60+k);
          pool.put(x.film.id,new Pick(x.film,(prior==null?0.7+0.08*match(x.film,delta):prior.score)+bonus,
            prior==null?"池外 · 内积":"池内 + 内积","检索 #"+k+(prior==null?"":" · "+prior.path)));
        }
        for(var event:votes.entrySet())if(event.getValue()>=4 && event.getKey()>0){
          r=st.executeQuery("select dst,v from related where src="+event.getKey()+" order by v desc,dst limit 30");
          while(r.next()){
            var f=films.get(r.getInt(1));
            if(!seen.contains(f.id)&&!votes.containsKey(f.id))pool.put(f.id,new Pick(f,0.92+0.1*r.getDouble(2),"反馈 · 邻居","根据新增高分电影 #"+event.getKey()));
          }
        }
      }
      if(uid==0){
        r=st.executeQuery("select id from rec where uid=0 order by pos");
        while(r.next()){
          var f=films.get(r.getInt(1));
          if(!votes.containsKey(f.id)){
            var p=new Pick(f,f.n/1000.0+0.08*match(f,delta),"热门兜底","无历史因子");
            offline.put(offline.size()+1,p);pool.put(f.id,p);
          }
        }
      }
      var list=mode.equals("A")?new ArrayList<>(offline.values()):mmr(pool.values(),l);
      var explore=new ArrayList<Pick>();
      for(var f:recent)if(all.containsKey(f.id)&&!votes.containsKey(f.id)){
        double m=match(f,taste)/Math.max(1,Math.sqrt(taste.values().stream().mapToDouble(d->d*d).sum()));
        double bonus=lang.equals(f.lang)?0.35:0;
        explore.add(new Pick(f,m+bonus+0.08*match(f,delta),"新片探索","内容匹配 "+String.format(Locale.ROOT,"%.3f",m)+" · "+f.lang+(bonus>0?" · 语言匹配":"")+" · 未参与离线训练"));
      }
      explore.sort(Comparator.comparingDouble(Pick::score).reversed().thenComparingInt(p->p.film.id));
      if(mode.equals("C")&&!explore.isEmpty()){
        if(list.size()==10)list.remove(9);
        list.add(explore.get(0));
      }
      return "{\"list\":"+picks(list)+",\"als\":"+picks(als)+",\"exact\":"+picks(exact)+",\"history\":"+picks(history)+
        ",\"feedback\":"+votes.size()+",\"size\":"+pool.size()+",\"newfilms\":"+picks(explore)+
        ",\"scheduled\":"+recent.stream().filter(f->f.since>today).count()+"}";
    }
  }
  static double match(Film f,Map<String,Double> p){
    return f.genre.stream().mapToDouble(g->p.getOrDefault(g,0.0)).sum()/Math.sqrt(Math.max(1,f.genre.size()));
  }
  static Map<String,String> form(String body){
    var data=new HashMap<String,String>();
    for(String part:body.split("&")){
      var kv=part.split("=",2);if(kv.length==2)data.put(kv[0],URLDecoder.decode(kv[1],StandardCharsets.UTF_8));
    }
    return data;
  }
  static void edit(String path,Map<String,String> d,Connection edits)throws Exception{
    if(path.equals("/add")){
      var name=d.get("title").strip();var lang=d.get("lang").strip();
      var genres=types(d.get("genres"));
      require(!name.isEmpty() && name.length()<=140 && lang.matches("[a-z]{2,3}") && !genres.isEmpty());
      var allowed=films.values().stream().flatMap(f->f.genre.stream()).collect(Collectors.toSet());
      require(allowed.containsAll(genres));
      try(var q=edits.prepareStatement("insert or ignore into catalog(title,genres,lang,since) values(?,?,?,?)")){
        q.setString(1,name);q.setString(2,String.join("|",genres));q.setString(3,lang);
        q.setLong(4,LocalDate.parse(d.get("date")).toEpochDay());q.executeUpdate();
      }
    }else{
      int uid=Integer.parseInt(d.get("uid")), id=Integer.parseInt(d.get("id")), v=Integer.parseInt(d.get("value"));
      require(uid>=0 && v>=0 && v<=5 && d.get("k").matches("[a-zA-Z0-9-]{1,64}"));
      require(v==0?id==0:films.containsKey(id)||additions(edits).stream().anyMatch(f->f.id==id&&f.since<=LocalDate.now(ZoneId.of("Asia/Taipei")).toEpochDay()));
      try(var q=edits.prepareStatement("insert or ignore into votes(k,uid,id,value) values(?,?,?,?)")){
        q.setString(1,d.get("k"));q.setInt(2,uid);q.setInt(3,id);q.setInt(4,v);q.executeUpdate();
      }
    }
  }
  static void verify(Connection db)throws Exception{
    int checked=0;
    try(var st=db.createStatement();var r=st.executeQuery("select * from pool order by uid,rr")){
      var a=new TreeMap<Integer,Integer>();var b=new ArrayList<Pick>();int current=-1;
      while(r.next()){
        int uid=r.getInt("uid");
        if(current!=-1 && uid!=current){
          require(mmr(b,lambda).stream().map(p->p.film.id).toList().equals(new ArrayList<>(a.values())));
          checked++;a.clear();b.clear();
        }
        current=uid;
        var f=films.get(r.getInt("id"));
        if(r.getInt("pos")>0)a.put(r.getInt("pos"),f.id);
        b.add(new Pick(f,r.getDouble("p"),"",""));
      }
      require(mmr(b,lambda).stream().map(p->p.film.id).toList().equals(new ArrayList<>(a.values())));
      System.out.println("PASS matched "+(checked+1));
    }
  }
  public static void main(String[] args)throws Exception{
    dbUrl="jdbc:sqlite:"+Path.of(args[0]).toRealPath().toUri()+"?mode=ro&immutable=1";
    sessionUrl="jdbc:sqlite:"+args[1];
    int port=Integer.parseInt(args[2]);
    String meta;
    try(var db=DriverManager.getConnection(dbUrl);var edits=DriverManager.getConnection(sessionUrl)){
      init(db,edits);
      if(port==0){verify(db);return;}
      var st=db.createStatement();
      var r=st.executeQuery("select json_group_array(uid) from (select distinct uid from seen order by uid)");r.next();
      var genres=films.values().stream().flatMap(f->f.genre.stream()).distinct().sorted().map(Studio::q).collect(Collectors.joining(","));
      meta="{\"users\":"+r.getString(1)+",\"lambda\":"+lambda+",\"genres\":["+genres+"],\"run\":"+q(Path.of(args[0]).getFileName().toString())+"}";
    }
    var server=HttpServer.create(new InetSocketAddress("127.0.0.1",port),16);
    server.createContext("/",ex->{
      String path=ex.getRequestURI().getPath(), body="{}", mime="application/json";int status=200;
      try(var db=DriverManager.getConnection(dbUrl);var edits=DriverManager.getConnection(sessionUrl)){
        require(("127.0.0.1:"+port).equals(ex.getRequestHeaders().getFirst("Host")));
        if(path.equals("/")){mime="text/html";body=Files.readString(Path.of("service/studio.html"));}
        else if(path.equals("/meta"))body=meta;
        else if(path.equals("/feed")){
          var d=form(ex.getRequestURI().getRawQuery());
          body=feed(db,edits,Integer.parseInt(d.get("uid")),d.get("mode"),Double.parseDouble(d.get("lambda")),d.getOrDefault("lang",""));
        }else if(path.equals("/vote")||path.equals("/add")){
          require(ex.getRequestMethod().equals("POST") && "1".equals(ex.getRequestHeaders().getFirst("X-MovieLab")));
          var data=ex.getRequestBody().readNBytes(4097);require(data.length<4097);
          edit(path,form(new String(data,StandardCharsets.UTF_8)),edits);
        }else status=404;
      }catch(Exception e){status=400;System.err.println(e.getClass().getSimpleName());}
      var buf=body.getBytes(StandardCharsets.UTF_8);
      ex.getResponseHeaders().set("Content-Type",mime+"; charset=utf-8");
      ex.getResponseHeaders().set("Cache-Control","no-store");
      ex.getResponseHeaders().set("Content-Security-Policy","default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'");
      ex.sendResponseHeaders(status,buf.length);try(var o=ex.getResponseBody()){o.write(buf);}
    });
    server.start();System.out.println("READY "+port);
  }
}
