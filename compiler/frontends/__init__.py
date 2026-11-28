"""Language-specific compiler frontend adapters."""
from .python_frontend import analyze_python
from .c_frontend import analyze as analyze_c
from .cpp_frontend import analyze as analyze_cpp
from .java_frontend import analyze as analyze_java
from .javascript_frontend import analyze as analyze_javascript

FRONTENDS = {"python": analyze_python, "c": analyze_c, "cpp": analyze_cpp,
             "java": analyze_java, "javascript": analyze_javascript}
__all__ = ["FRONTENDS"]
