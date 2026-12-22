import unittest
from m4.satellite import evidence
class RetainedTests(unittest.TestCase):
    def test_actual_retained_values(self):
        data=evidence()
        self.assertEqual(data['sourceRequests'],0)
        self.assertEqual(len(data['objects']),9)
        self.assertEqual({o['field'] for o in data['objects']},{'CMI','ACM','HT'})
        self.assertAlmostEqual(data['objects'][0]['site']['value'],241.40970335900784)
        for obj in data['objects']:
            self.assertEqual(len(obj['grid_5x5']),5)
            self.assertTrue(obj['receipt'])
