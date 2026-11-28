import unittest
from compiler.pipeline import compile_code

class SemanticAndTargetTests(unittest.TestCase):
    def test_python_semantic_stage_and_vm_target(self):
        result=compile_code('x = 2 + 3\nprint(x)\n','python')
        self.assertEqual(result['stages'][2]['status'],'success')
        self.assertEqual(result['stages'][5]['status'],'success')
        self.assertTrue(any(line.startswith('PRINT') for line in result['target_code']))
        self.assertIn('Target Code Generation', [s['name'] for s in result['stages']])

    def test_python_reports_possible_unresolved_name(self):
        result=compile_code('print(missing_value)\n','python')
        issues=result['semantic_report']['issues']
        self.assertTrue(any('missing_value' in item['message'] for item in issues))

    def test_native_target_backends_generate_real_output(self):
        samples={
            'c':'int main(void) { return 0; }',
            'cpp':'int main() { return 0; }',
            'java':'public class Main { public static void main(String[] args) {} }',
            'javascript':'function add(a,b) { return a+b; }'
        }
        for language,source in samples.items():
            with self.subTest(language=language):
                result=compile_code(source,language)
                self.assertEqual(result['stages'][5]['status'],'success')
                self.assertTrue(result['target_code']['instructions'])

if __name__=='__main__': unittest.main()
