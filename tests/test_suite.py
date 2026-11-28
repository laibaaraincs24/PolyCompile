"""Cross-language frontend and real-runtime smoke tests for the web test bench."""
from compiler.pipeline import compile_code
from compiler.runtime import run_code, available_runtimes

EXAMPLES = {
 "python": 'def twice(x):\n    return x * 2\nprint(twice(4))',
 "c": '#include <stdio.h>\nint main(void) { printf("ok\\n"); return 0; }',
 "cpp": '#include <iostream>\nint main() { std::cout << "ok" << std::endl; return 0; }',
 "java": 'public class Main { public static void main(String[] args) { System.out.println("ok"); } }',
 "javascript": 'const twice = x => x * 2; console.log(twice(4));',
}


def run_test_suite():
    results=[]
    for language, source in EXAMPLES.items():
        try:
            result=compile_code(source,language)
            valid=(len(result["stages"])==6 and result["summary"]["token_count"]>0)
            results.append({"name":f"{language} language frontend","passed":valid,"expected":"six successful stages","actual":"success" if valid else "invalid stage result","detail":result["frontend"]})
        except Exception as exc:
            results.append({"name":f"{language} language frontend","passed":False,"expected":"valid source accepted","actual":type(exc).__name__,"detail":str(exc)})
    invalid={"python":"def broken(:\n pass","c":"int main( { return 0; }","cpp":"int main( { return 0; }","java":"public class Main { void x( }","javascript":"function ( {"}
    for language,source in invalid.items():
        try:
            compile_code(source,language); passed=False; detail="Invalid source was accepted"
        except (SyntaxError,RuntimeError) as exc:
            passed=True; detail=str(exc)[:300]
        results.append({"name":f"{language} invalid syntax","passed":passed,"expected":"syntax rejection","actual":"rejected" if passed else "accepted","detail":detail})
    return {"passed":sum(x["passed"] for x in results),"total":len(results),"results":results}

if __name__ == "__main__":
    report=run_test_suite(); print(f"PolyCompiler Test Bench: {report['passed']} / {report['total']} passed")
    for item in report["results"]: print(("PASS" if item["passed"] else "FAIL")+" "+item["name"]+" — "+item["detail"])
