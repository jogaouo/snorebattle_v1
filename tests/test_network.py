"""真實loopback TCP對局：權威驗證、隱私、錯誤加入、斷線與回放。"""
from copy import deepcopy
from pathlib import Path
import json
import queue
import socket
import tempfile
import time
import unittest
from snorebattle.core import Game, Command, load_data
from snorebattle.network import RoomServer, RoomClient, snapshot, restore_view, frames, encode, PROTOCOL
from snorebattle.replay import Replay, state_digest

ROOT=Path(__file__).resolve().parents[1]


def receive(client,kind,timeout=4):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try: message=client.incoming.get(timeout=max(.01,end-time.monotonic()))
        except queue.Empty: break
        if message['type']==kind:return message
        if message['type']=='error':raise AssertionError(message['message'])
    raise AssertionError('未收到訊息：'+kind)


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.config,self.catalog=load_data(ROOT)
        self.config.update(duration=9,interval=1.5,initial_hand=3,slaps=2)
        self.temp=tempfile.TemporaryDirectory();self.clients=[];self.server=None

    def tearDown(self):
        for client in self.clients:client.close()
        if self.server:self.server.close()
        self.temp.cleanup()

    def room(self,role=0):
        self.server=RoomServer(self.config,self.catalog,role,port=0,bind='127.0.0.1',replay_dir=self.temp.name)
        return self.server

    def connect(self,host=False,code=None):
        s=self.server
        client=RoomClient(('127.0.0.1',s.port),s.code if code is None else code,s.token if host else '')
        self.clients.append(client);return client

    def pair(self,role=0):
        s=self.room(role);host=self.connect(True)
        self.assertEqual(receive(host,'welcome')['role'],role)
        receive(host,'waiting')
        guest=self.connect();self.assertEqual(receive(guest,'welcome')['role'],1-role)
        states=[receive(host,'state')['state'],receive(guest,'state')['state']]
        clients=[host,guest] if role==0 else [guest,host]
        self.assertEqual(states[0]['id'],states[1]['id'])
        return clients

    def send(self,client,action,uid=None,revision=None):
        client.send(dict(type='command',action=action,card_uid=uid,
                         revision=self.server.game.revision if revision is None else revision))

    def test_private_snapshot_and_preview_match_authority(self):
        g=Game(self.config,self.catalog,seed=9)
        g.emit('deck_shuffled',order=[c.uid for c in g.draw_pile])
        g.dispatch(Command(0,'to_cards',g.players[0].hand[0].uid,g.revision))
        for role in (0,1):
            payload=json.loads(encode(snapshot(g,role)))
            self.assertEqual(payload['players'][1-role]['hand'],[])
            self.assertNotIn('tool_used',payload)
            self.assertTrue(all('tool' not in p for p in payload['players']))
            self.assertNotIn('seed',payload);self.assertNotIn('draw_pile',payload)
            self.assertFalse(any(e['type']=='game_started' or 'order' in e for e in payload['events']))
            self.assertTrue(all('card_uid' not in e for e in payload['events'] if e['type']=='command_applied'))
            self.assertTrue(all('cards' not in e for e in payload['events'] if e['type']=='cards_drawn' and e['player']!=role))
            view=restore_view(payload)
            self.assertEqual(view.view(role),g.view(role))
            for x in (0,1.5,3,9):self.assertEqual(view.wave.value(x),g.wave.value(x))
        view=restore_view(json.loads(encode(snapshot(g,0))))
        for card in g.players[0].hand:
            a,b=g.preview_wave(card.uid),view.preview_wave(card.uid)
            if a:self.assertAlmostEqual(a.value(2.5),b.value(2.5))

    def test_both_roles_full_match_and_verified_replay(self):
        for card in self.catalog.values():card['copies']=2 if card['id'] in ('ripple','swell','quiet','blackout') else 0
        clients=self.pair(role=1)
        for _ in range(60):
            g=self.server.game
            if g.phase=='ended':break
            uid=None
            if g.phase=='action':
                action='slap' if g.active==1 and g.eligible() else 'score' if g.active==0 and g.eligible() else 'to_cards'
            else:
                card=next(iter(g.players[g.active].hand),None)
                action='play' if card else 'skip';uid=card.uid if card else None
            revision=g.revision+1;self.send(clients[g.active],action,uid)
            for role,client in enumerate(clients):
                state=receive(client,'state')['state']
                self.assertEqual(state['revision'],revision)
                self.assertEqual(state['players'][1-role]['hand'],[])
                self.assertEqual(restore_view(state).view(role),self.server.game.view(role))
        self.assertEqual(self.server.game.phase,'ended')
        self.server.close()
        replay=Replay(self.server.replay_path)
        while replay.step():pass
        self.assertEqual(state_digest(replay.game),state_digest(self.server.game))

    def test_wrong_turn_stale_revision_and_forged_player_are_rejected(self):
        clients=self.pair();g=self.server.game;before=state_digest(g)
        clients[1].send(dict(type='command',player=0,action='to_cards',revision=0))
        self.assertIn('不是此玩家',receive(clients[1],'rejected')['message'])
        self.assertEqual(state_digest(g),before)
        self.send(clients[0],'to_cards')
        for c in clients:receive(c,'state')
        before=state_digest(g)
        self.send(clients[0],'skip',revision=0)
        self.assertIn('過期',receive(clients[0],'rejected')['message'])
        self.send(clients[0],'play',uid=g.players[1].hand[0].uid)
        self.assertIn('手牌',receive(clients[0],'rejected')['message'])
        self.send(clients[0],'next')
        receive(clients[0],'rejected')
        self.assertEqual(state_digest(g),before)

    def test_wrong_password_full_room_and_disconnect(self):
        self.room();host=self.connect(True);receive(host,'welcome');receive(host,'waiting')
        bad=self.connect(code='wrong')
        self.assertIn('密碼',receive(bad,'error')['message'])
        guest=self.connect();receive(guest,'welcome')
        receive(host,'state');receive(guest,'state')
        third=self.connect();self.assertIn('已滿',receive(third,'error')['message'])
        guest.close()
        self.assertIn('離開',receive(host,'disconnected')['message'])
        before=state_digest(self.server.game);self.send(host,'to_cards')
        receive(host,'rejected');self.assertEqual(state_digest(self.server.game),before)

    def test_rules_mismatch_and_invalid_json_do_not_destroy_room(self):
        self.room()
        for content in (encode(dict(type='hello',protocol=PROTOCOL,rules='wrong')),b'not json\n'):
            with socket.create_connection(('127.0.0.1',self.server.port),timeout=3) as sock:
                sock.sendall(content);reply=json.loads(sock.recv(8192))
                self.assertEqual(reply['type'],'error')
        host=self.connect(True);receive(host,'welcome')
        self.assertTrue(self.server.thread.is_alive())

    def test_frames_handle_fragmentation_coalescing_and_bounds(self):
        raw=encode(dict(type='hello',text='測試'))
        buf,out=frames(b'',raw[:5]);self.assertEqual(out,[])
        buf,out=frames(buf,raw[5:]+raw);self.assertEqual(len(out),2);self.assertEqual(buf,b'')
        for raw in (b'[]\n',b'x'*50):
            with self.assertRaises(ValueError):frames(b'',raw,10)

    def test_occupied_port_and_client_eof(self):
        self.room()
        with self.assertRaises(OSError):
            RoomServer(self.config,self.catalog,port=self.server.port,bind='127.0.0.1')
        client=self.connect(True);receive(client,'welcome');receive(client,'waiting')
        self.server.close()
        self.assertIn('中斷',receive(client,'error')['message'])
