"""真實UDP探索與TCP點選憑證；封包驗證、去重、過期與多房間。"""
from pathlib import Path
import time
import unittest
from snorebattle.core import load_data
from snorebattle.discovery import RoomAnnouncer, RoomBrowser, TTL, MAGIC, DISCOVERY_VERSION, packet, parse
from snorebattle.network import RoomServer, RoomClient, PROTOCOL
from test_network import receive

ROOT=Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.config,self.catalog=load_data(ROOT)
        self.servers=[];self.clients=[];self.announcers=[];self.browsers=[]

    def tearDown(self):
        for b in self.browsers:b.close()
        for a in self.announcers:a.close()
        for c in self.clients:c.close()
        for s in self.servers:s.close()

    def room(self,role=0):
        server=RoomServer(self.config,self.catalog,role,port=0,bind='127.0.0.1',discovery=False)
        self.servers.append(server)
        host=RoomClient(('127.0.0.1',server.port),host_token=server.token);self.clients.append(host)
        receive(host,'welcome');receive(host,'waiting')
        announcer=RoomAnnouncer(server,port=0,bind='127.0.0.1');self.announcers.append(announcer)
        return server,host,announcer

    def browser(self,targets,rules):
        browser=RoomBrowser(rules,PROTOCOL,targets=targets);self.browsers.append(browser)
        return browser

    def wait_rooms(self,browser,count):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            rooms=browser.listing()
            if len(rooms)==count:return rooms
            time.sleep(.01)
        self.fail('房間探索未完成：'+browser.error)

    def test_udp_find_and_join_without_password_then_hide_started_room(self):
        server,host,announcer=self.room(role=1)
        browser=self.browser([('127.0.0.1',announcer.port)],server.rules)
        room=self.wait_rooms(browser,1)[0]
        self.assertEqual(room['address'],'127.0.0.1');self.assertEqual(room['port'],server.port)
        self.assertTrue(room['compatible']);self.assertEqual(room['host_role'],1)
        self.assertNotEqual(room['lan_token'],server.token)
        self.assertNotIn('code',room)
        guest=RoomClient((room['address'],room['port']),lan_token=room['lan_token']);self.clients.append(guest)
        self.assertEqual(receive(guest,'welcome')['role'],0)
        receive(host,'state');receive(guest,'state')
        self.assertIsNone(server.lan_info())
        self.assertEqual(browser.listing(now=room['last_seen']+TTL+.1),[])

    def test_multiple_rooms_deduplicate_and_expire(self):
        first,_,a=self.room();second,_,b=self.room()
        browser=self.browser([('127.0.0.1',a.port),('127.0.0.1',b.port)],first.rules)
        rooms=self.wait_rooms(browser,2)
        self.assertEqual({r['port'] for r in rooms},{first.port,second.port})
        browser.refresh();self.assertEqual(len(browser.listing()),2)
        first.close();second.close()
        self.assertEqual(browser.listing(now=max(r['last_seen'] for r in rooms)+TTL+1),[])

    def test_metadata_validation_version_mismatch_and_source_address(self):
        server,_,announcer=self.room()
        browser=self.browser([],server.rules)
        data=dict(type='room',nonce=browser.nonce,**server.lan_info())
        source=('192.168.1.20',announcer.port)
        for change in (dict(nonce='wrong'),dict(port=0),dict(port=True),dict(host_role=3),dict(lan_token=''),dict(name='x'*61)):
            browser.accept(dict(data,**change),source)
            self.assertEqual(browser.listing(),[])
        browser.accept(dict(data,host='attacker.example',rules='x'*64),source)
        room=browser.listing()[0]
        self.assertEqual(room['address'],'192.168.1.20');self.assertFalse(room['compatible'])
        browser.accept(data,source);self.assertTrue(browser.listing()[0]['compatible'])
        self.assertEqual(len(browser.listing()),1)
        for raw in (b'[]',b'broken',b'x'*2049):
            with self.assertRaises(ValueError):parse(raw)
        self.assertEqual(parse(packet(dict(magic=MAGIC,discovery=DISCOVERY_VERSION))),dict(magic=MAGIC,discovery=DISCOVERY_VERSION))

    def test_closed_unoccupied_rooms_are_not_announced(self):
        server=RoomServer(self.config,self.catalog,port=0,bind='127.0.0.1',discovery=False)
        self.servers.append(server)
        self.assertIsNone(server.lan_info())
        server.close();self.assertIsNone(server.lan_info())
