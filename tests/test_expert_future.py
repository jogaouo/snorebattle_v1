from pathlib import Path
import json,unittest
from copy import deepcopy
from snorebattle.core import Game,load_data
from snorebattle.replay import Replay,state_digest
from snorebattle.ai.expert import observe
from snorebattle.pve_tempo import make_demo_agent
ROOT=Path(__file__).resolve().parents[1]
class FutureTests(unittest.TestCase):
    def data(self,role):return json.loads((ROOT/'data/ai'/('expert_snorer_5s.json' if role==0 else 'expert_slapper_5s.json')).read_text(encoding='utf-8'))
    def test_both_roles_get_two_extra_seconds_without_changing_game(self):
        for role in (0,1):
            config,catalog=load_data(ROOT);g=Game(config,catalog,seed=51);g.active=role;g.phase='cards'
            p=self.data(role);a,observer=make_demo_agent(p,1);before=state_digest(g);original=g.stat('preview',role)
            o=observer(g)
            self.assertEqual(o['preview_length'],original+2)
            self.assertEqual(o['_position'].config['preview'],g.config['preview']+2)
            self.assertEqual(g.stat('preview',role),original);self.assertEqual(state_digest(g),before)
            g.apply_effect(dict(kind='preview',amount=1,target='self'))
            self.assertEqual(observer(g)['preview_length'],original+3)
    def test_blackout_still_hides_future_and_exact_formula(self):
        config,catalog=load_data(ROOT);g=Game(config,catalog,seed=51);g.phase='cards'
        g.apply_effect(dict(kind='blackout',duration=6,target='self'))
        _,observer=make_demo_agent(self.data(0),1);o=observer(g)
        self.assertTrue(o['blind']);self.assertEqual(o['future'],[]);self.assertEqual(o['plans'],{})
        self.assertIsNone(o['_position'].formula)
    def test_medium_observer_not_affected(self):
        config,catalog=load_data(ROOT);g=Game(config,catalog,seed=51)
        self.assertEqual(observe(g)['preview_length'],g.stat('preview',g.active))
    def test_extra_visibility_changes_reported_blunder_to_invert_defense(self):
        path=Path('C:/Users/john/Desktop/snorebattle/saves/replays/a56ce8b722154088845052d732b96a74.json')
        if not path.exists():self.skipTest('本機回放不存在')
        r=Replay(path);r.seek(50);g=r.game
        a,observer=make_demo_agent(self.data(0),1);o=observer(g)
        self.assertEqual(o['x'],38.5);self.assertEqual(o['preview_length'],3)
        self.assertAlmostEqual(o['plans']['current']['opponent'],159.09902576697348)
        allowed,reason=a.choices(o)
        self.assertEqual({c['id'] for c in o['hand'] if ('play',c['uid']) in allowed},{'invert'})
        action,uid=a.choose(o)
        self.assertEqual(action,'play');self.assertEqual(next(c.definition for c in g.players[0].hand if c.uid==uid),'invert')
if __name__=='__main__':unittest.main()
