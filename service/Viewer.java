import com.sun.net.httpserver.*;
import java.net.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.sql.*;

public class Viewer {
  static String json(Connection db, String sql, int user) throws SQLException {
    try (var q=db.prepareStatement(sql)) {
      if(sql.contains("?")) q.setInt(1,user);
      try(var r=q.executeQuery()){ if(!r.next()) throw new SQLException(); return r.getString(1); }
    }
  }
  static String data(Connection db,int user) throws SQLException {
    String meta=json(db,"select json_object('run',run,'pct',pct,'cut',cut,'boundary',boundary) from info",user);
    String uids=json(db,"select json_group_array(uid) from (select distinct uid from seen order by uid)",user);
    String history=json(db,"select json_group_array(json_array(id,title,genres,score,ts)) from (select * from seen join films using(id) where uid=? order by ts desc,id limit 30)",user);
    String lists=json(db,"select json_group_array(json_array(kind,pos,id,title,genres,score,n)) from (select * from rec join films using(id) where uid=? order by kind,pos)",user);
    String count=json(db,"select count(*) from seen where uid=?",user);
    return "[ "+meta+","+uids+","+history+","+lists+","+count+"]";
  }
  public static void main(String[] args) throws Exception {
    var file=Path.of(args[0]).toRealPath();
    String url="jdbc:sqlite:"+file.toUri()+"?mode=ro&immutable=1";
    String html=Files.readString(Path.of("service/index.html"));
    try(var db=DriverManager.getConnection(url)){data(db,0);}
    var server=HttpServer.create(new InetSocketAddress("127.0.0.1",Integer.parseInt(args[1])),16);
    server.createContext("/", ex->{
      String path=ex.getRequestURI().getPath();
      String body="Not found", type="text/plain"; int status=404;
      try {
        if(path.equals("/")){type="text/html"; body=html;status=200;}
        if(path.matches("/api/[0-9]{1,6}")){
          try(var db=DriverManager.getConnection(url)){
            body=data(db,Integer.parseInt(path.substring(5))); type="application/json";status=200;
          }
        }
      }catch(Exception e){status=500;body="Snapshot unavailable";e.printStackTrace();}
      byte[] bytes=body.getBytes(StandardCharsets.UTF_8);
      ex.getResponseHeaders().set("Content-Type",type+"; charset=utf-8");
      ex.getResponseHeaders().set("Cache-Control","no-store");
      ex.sendResponseHeaders(status,bytes.length);
      try(var output=ex.getResponseBody()){output.write(bytes);}
    });
    server.start();
    System.out.println("READY http://127.0.0.1:"+args[1]);
  }
}
