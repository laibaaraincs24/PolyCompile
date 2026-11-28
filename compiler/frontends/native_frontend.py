"""Native-toolchain syntax frontends for C, C++, Java and JavaScript."""
import json, os, shutil, subprocess, tempfile
from pathlib import Path


def _invoke(args, cwd):
    try:
        return subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=12, check=False, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise SyntaxError("Language frontend validation timed out after 12 seconds.") from exc


def analyze_native(source: str, language: str):
    # A language-specific scanner. It preserves preprocessor directives and ignores
    # comments/strings when recognizing lexical boundaries.
    tokens=[]; i=0; line=1; col=1; n=len(source)
    keywords={
      "c": set("auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while _Bool _Complex".split()),
      "cpp": set("alignas auto bool break case catch char class const constexpr continue default delete do double else enum explicit export extern false float for friend goto if inline int long namespace new noexcept nullptr operator private protected public register return short signed sizeof static struct switch template this throw true try typedef typename union unsigned using virtual void volatile while".split()),
      "java": set("abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null var".split()),
      "javascript": set("async await break case catch class const continue debugger default delete do else export extends false finally for function if import in instanceof let new null return super switch this throw true try typeof undefined var void while with yield".split())}
    multi=(">>=","<<=","===","!==","=>","==","!=","<=",">=","++","--","+=","-=","*=","/=","%=","&&","||","<<",">>","->","::","...")
    while i<n:
      ch=source[i]; start=(line,col)
      if ch.isspace():
        if ch=="\n": line+=1; col=1
        else: col+=1
        i+=1; continue
      if source.startswith("//",i):
        j=source.find("\n",i); j=n if j<0 else j
        value=source[i:j]; tokens.append(("COMMENT",value,start)); col+=len(value); i=j; continue
      if source.startswith("/*",i):
        j=source.find("*/",i+2); j=n-2 if j<0 else j
        value=source[i:j+2]; tokens.append(("COMMENT",value,start))
        lines=value.count("\n"); line+=lines; col=(len(value.rsplit("\n",1)[-1])+1) if lines else col+len(value); i=j+2; continue
      if language=="python" and ch=="#":
        j=source.find("\n",i); j=n if j<0 else j; value=source[i:j]; tokens.append(("COMMENT",value,start)); col+=len(value); i=j; continue
      if language in ("c","cpp") and ch=="#" and (i==0 or source[i-1]=="\n"):
        j=source.find("\n",i); j=n if j<0 else j; value=source[i:j]; tokens.append(("PREPROCESSOR",value,start)); col+=len(value); i=j; continue
      if ch in "\"'`":
        q=ch; j=i+1
        while j<n:
          if source[j]=="\\": j+=2; continue
          if source[j]==q: j+=1; break
          j+=1
        value=source[i:j]; tokens.append(("STRING",value,start)); lines=value.count("\n"); line+=lines; col=(len(value.rsplit("\n",1)[-1])+1) if lines else col+len(value); i=j; continue
      if ch.isalpha() or ch=="_" or ch=="$":
        j=i+1
        while j<n and (source[j].isalnum() or source[j] in "_$"): j+=1
        value=source[i:j]; tokens.append(("KEYWORD" if value in keywords[language] else "IDENTIFIER",value,start)); col+=len(value); i=j; continue
      if ch.isdigit():
        j=i+1
        while j<n and (source[j].isalnum() or source[j] in "._"): j+=1
        value=source[i:j]; tokens.append(("NUMBER",value,start)); col+=len(value); i=j; continue
      op=next((x for x in multi if source.startswith(x,i)),None)
      value=op or ch; typ="OPERATOR" if value in "+-*/%=<>!&|^~?:." or value in multi else "SYMBOL"
      tokens.append((typ,value,start)); i+=len(value); col+=len(value)
    with tempfile.TemporaryDirectory(prefix="poly_frontend_") as tmp:
      folder=Path(tmp)
      if language in ("c","cpp"):
        compiler=(shutil.which("gcc") or shutil.which("clang")) if language=="c" else (shutil.which("g++") or shutil.which("clang++"))
        if not compiler: raise RuntimeError("C/C++ syntax analysis requires GCC or Clang on PATH.")
        suffix=".c" if language=="c" else ".cpp"; file=folder/("source"+suffix); file.write_text(source,encoding="utf-8")
        cmd=[compiler,"-std=c11" if language=="c" else "-std=c++17","-fsyntax-only",str(file)]
        proc=_invoke(cmd,folder)
      elif language=="java":
        javac=shutil.which("javac")
        if not javac: raise RuntimeError("Java syntax analysis requires a JDK (javac) on PATH.")
        file=folder/"Main.java"; file.write_text(source,encoding="utf-8"); proc=_invoke([javac,str(file)],folder)
      else:
        node=shutil.which("node")
        if not node: raise RuntimeError("JavaScript syntax analysis requires Node.js on PATH.")
        file=folder/"source.js"; file.write_text(source,encoding="utf-8"); proc=_invoke([node,"--check",str(file)],folder)
      if proc.returncode:
        detail=(proc.stderr or proc.stdout).strip().replace(str(folder), "<source>")
        err = SyntaxError(f"{language.upper()} syntax validation failed:\n{detail[:5000]}")
        err.tokens = [{"type": t, "value": v, "line": pos[0], "column": pos[1]} for t, v, pos in tokens]
        raise err
      if language in ("c", "cpp"):
        ast_compiler=shutil.which("clang") if language=="c" else shutil.which("clang++")
        if not ast_compiler:
          raise RuntimeError("Clang is required for structured C/C++ AST visualization; syntax validation succeeded but this AST adapter is unavailable.")
        ast_cmd=[ast_compiler,"-std=c11" if language=="c" else "-std=c++17","-Xclang","-ast-dump=json","-fsyntax-only",str(file)]
        ast_proc=_invoke(ast_cmd,folder)
        if ast_proc.returncode: raise RuntimeError("Clang AST extraction failed: "+ast_proc.stderr[:3000])
        ast_tree=_normalize_clang(json.loads(ast_proc.stdout))
      elif language=="java":
        ast_tree=_java_ast(source,folder)
      else:
        ast_tree=_javascript_ast(source,folder)
    out=[{"type":t,"value":v,"line":pos[0],"column":pos[1]} for t,v,pos in tokens]
    # Native ASTs are compiler-specific. Report the real frontend and a transparent
    # source outline instead of pretending this token stream is a complete AST.
    outline={"frontend": {"c":"GCC/Clang C11","cpp":"GCC/Clang C++17","java":"JDK javac","javascript":"Node.js V8"}[language],
             "validated":True,"source_lines":source.count("\n")+1,
             "top_level_constructs":_outline(tokens,language)}
    outline["ast"] = ast_tree
    return out, outline


def _outline(tokens, language):
    starts=[]
    markers={"if":"conditional","for":"loop","while":"loop","switch":"selection","class":"class","struct":"structure","function":"function","return":"return","import":"import"}
    for kind, value, pos in tokens:
      if kind=="KEYWORD" and value in markers:
        starts.append({"kind":markers[value],"keyword":value,"line":pos[0],"column":pos[1]})
      elif language=="javascript" and value=="function":
        starts.append({"kind":"function","keyword":"function","line":pos[0],"column":pos[1]})
    return starts


def _normalize_clang(node, depth=0, budget=None):
    if budget is None: budget=[5000]
    if depth>40 or budget[0]<=0: return None
    budget[0]-=1
    loc=node.get('loc') or node.get('range',{}).get('begin',{})
    if loc.get('includedFrom') or node.get('isImplicit'):
        return None
    if depth > 0 and not any(k in loc for k in ('line','file','offset')):
        return None
    kind=node.get('kind','Node')
    name=node.get('name') or node.get('opcode') or node.get('value')
    detail=kind + (': '+str(name) if name else '')
    out={'name':kind,'detail':detail,'line':loc.get('line'),'column':loc.get('col'),'children':[]}
    for child in node.get('inner',[]):
        item=_normalize_clang(child,depth+1,budget)
        if item: out['children'].append(item)
    return out


def _java_ast(source, folder):
    import base64
    helper=Path(__file__).with_name('JavaAstDump.java')
    java=shutil.which('java')
    javac=shutil.which('javac')
    if not java or not javac: raise RuntimeError('Java AST extraction requires a JDK (java and javac) on PATH.')
    encoded=base64.b64encode(source.encode()).decode()
    build=_invoke([javac, '-d', str(folder), str(helper)], folder)
    if build.returncode:
        raise RuntimeError('JDK AST helper compilation failed: '+(build.stderr or build.stdout)[:3000])
    proc=_invoke([java, '-cp', str(folder), 'JavaAstDump', encoded],folder)
    if proc.returncode:
        raise RuntimeError('JDK AST extraction failed: '+(proc.stderr or proc.stdout)[:3000])
    return json.loads(proc.stdout)


def _javascript_ast(source, folder):
    node=shutil.which('node')
    if not node: raise RuntimeError('JavaScript AST extraction requires Node.js.')
    script=r'''const ts=require(process.argv[1]); const fs=require('fs'); const src=fs.readFileSync(0,'utf8'); const sf=ts.createSourceFile('source.js',src,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS); let count=0; function cv(n,d=0){if(d>40||count++>5000)return null;let p=sf.getLineAndCharacterOfPosition(n.getStart(sf));let x={name:ts.SyntaxKind[n.kind],detail:n.getText(sf).slice(0,180),line:p.line+1,column:p.character+1,children:[]};ts.forEachChild(n,c=>{let y=cv(c,d+1);if(y)x.children.push(y)});return x} process.stdout.write(JSON.stringify(cv(sf)));'''
    # Resolve the TypeScript compiler API bundled with the Node installation.
    node_path=Path(node).resolve(); ts_path=node_path.parent.parent/'lib/node_modules/typescript/lib/typescript.js'
    if not ts_path.exists():
        probe=subprocess.run([node,'-p',"require.resolve('typescript')"],text=True,capture_output=True)
        if probe.returncode: raise RuntimeError('JavaScript AST requires the TypeScript compiler API.')
        ts_path=Path(probe.stdout.strip())
    proc=subprocess.run([node,'-e',script,str(ts_path)],input=source,text=True,capture_output=True,timeout=12,check=False)
    if proc.returncode: raise RuntimeError('JavaScript AST extraction failed: '+proc.stderr[:2000])
    return json.loads(proc.stdout)
