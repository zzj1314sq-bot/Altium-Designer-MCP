import unittest
from unittest.mock import patch
import instance_guard as guard


class GuardTests(unittest.TestCase):
    def test_classify_visible_and_windowless(self):
        with patch.object(guard, '_list_x2_processes', return_value=[
                {'pid': 1, 'working_set': 1024}, {'pid': 2, 'working_set': 1024}]), \
             patch.object(guard, '_visible_titled_windows', return_value={1: ['AD']}):
            result = guard.classify()
        self.assertEqual([i['state'] for i in result['instances']],
                         ['running-visible', 'windowless'])

    def test_sweep_requires_both_samples(self):
        def sample(*pids):
            return {'instances': [{'pid': p, 'state': 'windowless'} for p in pids]}
        with patch.object(guard, 'classify', side_effect=[sample(2, 3), sample(2, 4)]), \
             patch.object(guard.time, 'sleep'):
            result = guard.sweep(settle=1)
        self.assertEqual({i['pid']: i['state'] for i in result['instances']},
                         {2: 'orphan-unowned', 4: 'windowless'})
        self.assertNotIn(3, [i['pid'] for i in result['instances']])


if __name__ == '__main__':
    unittest.main()
