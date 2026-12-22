import copy
import socket
import unittest
from . import differences, network_guard

class AuditTests(unittest.TestCase):
    def test_specific_categories(self):
        baseline = dict(units='%', timestamps={}, identity={}, inputId='synthetic', receiptHash='synthetic',
                        frames=[dict(indices=[1,2], mask=[False,True], values=[50,None], towns={'a':50}, validUtc='synthetic')])
        self.assertEqual(differences(baseline, copy.deepcopy(baseline)), [])
        for key in ('units','timestamps','identity','inputId','receiptHash'):
            changed = copy.deepcopy(baseline); changed[key] = 'changed'
            self.assertEqual(differences(baseline, changed), [key+' integrity failure'])
        for key in ('indices','mask','values','towns','validUtc'):
            changed = copy.deepcopy(baseline); changed['frames'][0][key] = 'changed'
            self.assertEqual(differences(baseline, changed), [key+' integrity failure'])

    def test_attempt_count_and_restore(self):
        original = socket.socket
        with network_guard() as attempts:
            with self.assertRaisesRegex(RuntimeError, 'network attempt blocked'):
                socket.socket()
            self.assertEqual(len(attempts), 1)
        self.assertIs(socket.socket, original)
