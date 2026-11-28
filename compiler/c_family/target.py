"""Stage 6 - educational stack-machine code generated from the (optimized) TAC."""
from .tac import parse, is_name

BIN = {"ADD": "ADD", "SUB": "SUB", "MULT": "MUL", "DIV": "DIV", "IDIV": "IDIV", "MOD": "MOD",
       "LT": "CMP_LT", "GT": "CMP_GT", "LTE": "CMP_LE", "GTE": "CMP_GE", "EQ": "CMP_EQ", "NOTEQ": "CMP_NE"}
UN = {"NEG": "NEG", "NOT": "NOT", "CAST_INT": "TO_INT", "CAST_DOUBLE": "TO_DOUBLE", "CAST_BOOL": "TO_BOOL"}


def _push(a):
    return f"LOAD {a}" if is_name(a) else f"PUSH {a}"


def generate(tac_lines):
    out = ["; PolyCompile educational stack-machine target code (C/C++ subset)",
           "; Not native machine code: expressions are evaluated on an operand stack."]
    for line in tac_lines:
        i = parse(line); k = i[0]
        if k in ("module_begin", "module_end"): continue
        if k == "fbegin": out.append(f"FUNC {i[1]}({', '.join(i[2])})")
        elif k == "fend": out.append(f"END_FUNC {i[1]}")
        elif k == "label": out.append(f"{i[1]}:")
        elif k == "goto": out.append(f"  JUMP {i[1]}")
        elif k == "if": out += [f"  {_push(i[2])}", f"  JUMP_IF_{'TRUE' if i[1] else 'FALSE'} {i[3]}"]
        elif k == "copy": out += [f"  {_push(i[2])}", f"  STORE {i[1]}"]
        elif k == "bin": out += [f"  {_push(i[2])}", f"  {_push(i[4])}", f"  {BIN[i[3]]}", f"  STORE {i[1]}"]
        elif k == "un": out += [f"  {_push(i[3])}", f"  {UN[i[2]]}", f"  STORE {i[1]}"]
        elif k == "array": out.append(f"  ALLOC {i[1]} {i[2]}")
        elif k == "load": out += [f"  {_push(i[3])}", f"  ALOAD {i[2]}", f"  STORE {i[1]}"]
        elif k == "store": out += [f"  {_push(i[2])}", f"  {_push(i[3])}", f"  ASTORE {i[1]}"]
        elif k == "call":
            out += [f"  {_push(a)}" for a in i[3]]
            out.append(f"  CALL {i[2]} {len(i[3])}")
            out.append(f"  STORE {i[1]}" if i[1] else "  POP")
        elif k == "ret":
            if i[1] is not None: out.append(f"  {_push(i[1])}")
            out.append("  RET")
        elif k == "printf":
            out += [f"  {_push(a)}" for a in i[2]]
            out.append(f"  PRINTF {i[1]} {len(i[2])}")
        elif k == "cout": out += [f"  {_push(i[1])}", "  PRINT_VALUE"]
        elif k == "cout_char": out += [f"  {_push(i[1])}", "  PRINT_CHAR"]
        elif k == "cout_str": out.append(f"  PRINT_STR {i[1]}")
        elif k == "cout_endl": out.append("  PRINT_NEWLINE")
    out.append("HALT")
    return out
