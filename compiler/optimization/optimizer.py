
"""Small, explainable TAC optimizer.

Supports constant folding and constant propagation.
Preserves control-flow labels and jump instructions.
"""

import re


class Optimizer:
    NUMBER_PATTERN = r"-?\d+(?:\.\d+)?"
    TEMP_PATTERN = r"t\d+"

    def __init__(self):
        self.report = {
            "constant_folding": 0,
            "constant_propagation": 0,
            "instructions_removed": 0
        }

    @staticmethod
    def _format_number(value):
        if float(value).is_integer():
            return int(value)
        return round(value, 8)

    def optimize(self, instructions):
        self.report = {
            "constant_folding": 0,
            "constant_propagation": 0,
            "instructions_removed": 0
        }

        optimized = []
        constants = {}

        for instruction in instructions:

            # Preserve control-flow instructions.
            if (
                instruction.endswith(":")
                or instruction.startswith("ifFalse ")
                or instruction.startswith("goto ")
            ):
                for name, value in constants.items():
                    instruction = re.sub(
                        rf"\b{re.escape(name)}\b",
                        str(value),
                        instruction
                    )

                optimized.append(instruction)

                # Do not propagate constants across control-flow boundaries.
                constants.clear()
                continue

            if " = " not in instruction:
                optimized.append(instruction)
                continue

            left, right = instruction.split(" = ", 1)

            # Constant propagation.
            for name, value in constants.items():
                updated = re.sub(
                    rf"\b{re.escape(name)}\b",
                    str(value),
                    right
                )

                if updated != right:
                    self.report["constant_propagation"] += 1

                right = updated

            # Constant folding.
            arithmetic = re.fullmatch(
                rf"({self.NUMBER_PATTERN})\s*([+\-*/%])\s*"
                rf"({self.NUMBER_PATTERN})",
                right
            )

            if arithmetic:
                a = float(arithmetic.group(1))
                operator = arithmetic.group(2)
                b = float(arithmetic.group(3))

                if operator == "+":
                    result = a + b
                elif operator == "-":
                    result = a - b
                elif operator == "*":
                    result = a * b
                elif operator == "/":
                    if b == 0:
                        optimized.append(f"{left} = {right}")
                        constants.pop(left, None)
                        continue
                    result = a / b
                else:
                    if b == 0:
                        optimized.append(f"{left} = {right}")
                        constants.pop(left, None)
                        continue
                    result = a % b

                result = self._format_number(result)

                self.report["constant_folding"] += 1
                constants[left] = result

                if not re.fullmatch(self.TEMP_PATTERN, left):
                    optimized.append(f"{left} = {result}")
                else:
                    self.report["instructions_removed"] += 1

            else:
                # Direct numeric assignment.
                if re.fullmatch(self.NUMBER_PATTERN, right):
                    value = self._format_number(float(right))
                    constants[left] = value

                    if not re.fullmatch(self.TEMP_PATTERN, left):
                        optimized.append(f"{left} = {value}")
                    else:
                        self.report["instructions_removed"] += 1

                else:
                    constants.pop(left, None)
                    optimized.append(f"{left} = {right}")

        return optimized
