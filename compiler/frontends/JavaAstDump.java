import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.tools.*;
import java.net.URI;
import java.util.*;

public class JavaAstDump {
  static class Source extends SimpleJavaFileObject {
    final String code;
    Source(String code) { super(URI.create("string:///Main.java"), Kind.SOURCE); this.code=code; }
    public CharSequence getCharContent(boolean ignore) { return code; }
  }
  static String esc(String s) { return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r"); }
  static class Node { String kind, detail; long line, col; List<Node> children=new ArrayList<>(); }
  static class Builder extends TreeScanner<Void,Node> {
    Trees trees; CompilationUnitTree unit;
    Builder(Trees t, CompilationUnitTree u){trees=t;unit=u;}
    @Override public Void scan(Tree tree, Node parent) {
      if(tree==null) return null;
      Node n=new Node(); n.kind=tree.getKind().toString(); n.detail=tree.toString();
      long p=trees.getSourcePositions().getStartPosition(unit,tree);
      if(p>=0){ n.line=unit.getLineMap().getLineNumber(p); n.col=unit.getLineMap().getColumnNumber(p); }
      if(parent!=null) parent.children.add(n);
      return super.scan(tree,n);
    }
  }
  static void print(Node n) {
    System.out.print("{\"name\":\""+esc(n.kind)+"\",\"detail\":\""+esc(n.detail.length()>180?n.detail.substring(0,180)+"…":n.detail)+"\",\"line\":"+n.line+",\"column\":"+n.col+",\"children\":[");
    for(int i=0;i<n.children.size();i++){if(i>0)System.out.print(",");print(n.children.get(i));}
    System.out.print("]}");
  }
  public static void main(String[] a) throws Exception {
    String code=new String(java.util.Base64.getDecoder().decode(a[0]), java.nio.charset.StandardCharsets.UTF_8);
    JavaCompiler c=ToolProvider.getSystemJavaCompiler(); DiagnosticCollector<JavaFileObject> ds=new DiagnosticCollector<>();
    JavacTask task=(JavacTask)c.getTask(null,null,ds,Arrays.asList("-proc:none"),null,Arrays.asList(new Source(code)));
    CompilationUnitTree unit=task.parse().iterator().next(); Trees trees=Trees.instance(task);
    Node root=new Node();root.kind="CompilationUnit";root.detail="Java source file";
    new Builder(trees,unit).scan(unit,root);
    print(root);
  }
}
