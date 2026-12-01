"""Tests de FindWord.

Lancer avec :  python manage.py test findapp
(les tests utilisent SQLite et la couche de channels en mémoire, voir settings.py)
"""
import json

from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, TestCase, TransactionTestCase

from findword.asgi import application

from .consumers import ChatConsumer
from .models import BugModel, FriendsModel, GameModel


#++++++++++++++++++++++++++++++++ Configuration ++++++++++++++++++++++++++++++++#
class SettingsTests(TestCase):
    """Les causes du bug "la partie ne se lance pas" ne doivent pas revenir."""

    def test_asgi_application_serves_http_and_websocket(self):
        self.assertEqual(settings.ASGI_APPLICATION, 'findword.asgi.application')
        self.assertIn('http', application.application_mapping)
        self.assertIn('websocket', application.application_mapping)

    def test_runserver_supports_websockets(self):
        # Sans daphne en premier, "runserver" est un serveur WSGI : pas de WebSocket.
        self.assertEqual(settings.INSTALLED_APPS[0], 'daphne')

    def test_channel_layer_is_usable_without_external_redis(self):
        self.assertEqual(
            settings.CHANNEL_LAYERS['default']['BACKEND'],
            'channels.layers.InMemoryChannelLayer',
        )


#++++++++++++++++++++++++++++++++ WebSocket ++++++++++++++++++++++++++++++++#
class RoomSocketTests(TransactionTestCase):
    """Passe par l'application ASGI complète, comme le navigateur (même URL que room.js)."""

    def setUp(self):
        ChatConsumer.user_connections.clear()
        ChatConsumer.ready_states.clear()
        self.alice = User.objects.create_user('alice', password='pw')
        self.bob = User.objects.create_user('bob', password='pw')
        self.carl = User.objects.create_user('carl', password='pw')
        GameModel.objects.create(room_name='room1', player1='alice', player2='bob', word='')
        GameModel.objects.create(room_name='room2', player1='carl', word='')
        self.sockets = []

    async def asyncTearDown(self):
        for socket in self.sockets:
            await socket.disconnect()
        await get_channel_layer().flush()

    # --- outils ---
    def session_cookie(self, user):
        client = Client()
        client.force_login(user)
        return client.cookies[settings.SESSION_COOKIE_NAME].value

    async def open_socket(self, user, room='room1'):
        headers = [(b'origin', b'http://testserver')]
        if user is not None:
            cookie = await sync_to_async(self.session_cookie)(user)
            headers.append((b'cookie', f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode()))
        socket = WebsocketCommunicator(application, f'/ws/findword/room/{room}/', headers=headers)
        self.sockets.append(socket)
        connected, _ = await socket.connect()
        return socket, connected

    async def receive_all(self, socket):
        messages = []
        while not await socket.receive_nothing(timeout=0.3):
            output = await socket.receive_output()
            if output['type'] == 'websocket.close':
                messages.append({'closed': output.get('code')})
                break
            messages.append(json.loads(output['text']))
        return messages

    async def join_both(self):
        alice, _ = await self.open_socket(self.alice)
        bob, _ = await self.open_socket(self.bob)
        await self.receive_all(alice)
        await self.receive_all(bob)
        return alice, bob

    async def send_ready(self, socket, user, state='ready', text=''):
        await socket.send_json_to({
            'message': 'ready_state', 'state': state, 'user': user, 'input_text': text,
        })

    async def game(self, room='room1'):
        return await sync_to_async(GameModel.objects.get)(room_name=room)

    # --- connexion ---
    async def test_player_can_connect_with_the_url_used_by_room_js(self):
        socket, connected = await self.open_socket(self.alice)
        self.assertTrue(connected)
        messages = await self.receive_all(socket)
        self.assertIn({'message': 'sync', 'in_game': False}, messages)

    async def test_anonymous_user_is_rejected(self):
        _, connected = await self.open_socket(None)
        self.assertFalse(connected)

    async def test_user_outside_the_game_is_rejected(self):
        socket, _ = await self.open_socket(self.carl, room='room1')
        self.assertEqual(await self.receive_all(socket), [{'closed': 4003}])

    async def test_reconnecting_player_replaces_old_connection(self):
        old_alice, _ = await self.open_socket(self.alice)
        bob, _ = await self.open_socket(self.bob)
        await self.receive_all(old_alice)
        await self.receive_all(bob)

        new_alice, connected = await self.open_socket(self.alice)
        self.assertTrue(connected)
        self.assertIn({'closed': 4001}, await self.receive_all(old_alice))
        await self.receive_all(new_alice)
        await self.receive_all(bob)

        # La nouvelle connexion fonctionne normalement
        await self.send_ready(new_alice, 'alice')
        self.assertIn({'message': 'ready_state', 'user': 'alice', 'state': True},
                      await self.receive_all(bob))

    # --- état prêt ---
    async def test_opponent_sees_when_player_is_ready(self):
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice')

        self.assertIn({'message': 'ready_state', 'user': 'alice', 'state': True},
                      await self.receive_all(bob))
        self.assertTrue((await self.game()).player1_ready)

    async def test_opponent_sees_when_player_is_no_longer_ready(self):
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice')
        await self.send_ready(alice, 'alice', state='notready')

        messages = await self.receive_all(bob)
        self.assertEqual(messages[-1], {'message': 'ready_state', 'user': 'alice', 'state': False})

    async def test_game_starts_when_both_players_are_ready(self):
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice')
        await self.send_ready(bob, 'bob')

        self.assertIn({'message': 'start'}, await self.receive_all(alice))
        self.assertIn({'message': 'start'}, await self.receive_all(bob))
        game = await self.game()
        self.assertFalse(game.player1_ready)
        self.assertFalse(game.player2_ready)

    async def test_game_does_not_start_with_only_one_player_ready(self):
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice')

        self.assertNotIn({'message': 'start'}, await self.receive_all(alice))
        self.assertNotIn({'message': 'start'}, await self.receive_all(bob))

    async def test_game_does_not_start_when_opponent_is_disconnected(self):
        alice, bob = await self.join_both()
        await self.send_ready(bob, 'bob')
        await bob.disconnect()
        self.sockets.remove(bob)

        self.assertIn({'message': 'player_left', 'user': 'bob'}, await self.receive_all(alice))
        await self.send_ready(alice, 'alice')
        self.assertNotIn({'message': 'start'}, await self.receive_all(alice))

    async def test_ready_state_is_restored_after_reload(self):
        alice, bob = await self.join_both()
        await self.send_ready(bob, 'bob')
        await self.receive_all(alice)

        # Bob recharge la page : il reste prêt et la partie peut démarrer
        await bob.disconnect()
        self.sockets.remove(bob)
        bob, _ = await self.open_socket(self.bob)
        self.assertIn({'message': 'ready_state', 'user': 'bob', 'state': True},
                      await self.receive_all(alice))
        await self.send_ready(alice, 'alice')
        self.assertIn({'message': 'start'}, await self.receive_all(bob))

    async def test_messages_do_not_leak_to_other_rooms(self):
        carl, _ = await self.open_socket(self.carl, room='room2')
        await self.receive_all(carl)
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice')
        await self.send_ready(bob, 'bob')

        self.assertEqual(await self.receive_all(carl), [])

    async def test_text_is_saved_when_ready_during_a_round(self):
        await sync_to_async(GameModel.objects.filter(room_name='room1').update)(in_game_state=True)
        alice, bob = await self.join_both()
        await self.send_ready(alice, 'alice', text='grand animal marin')

        await self.receive_all(bob)
        self.assertEqual((await self.game()).player1_text, 'grand animal marin')

    # --- triche ---
    async def test_player_cannot_rate_for_opponent(self):
        alice, bob = await self.join_both()
        await bob.send_json_to({'message': 'rate', 'note': 4, 'user': 'alice'})
        await self.receive_all(bob)

        game = await self.game()
        self.assertIsNone(game.player1_note)
        self.assertEqual(game.player2_note, 4)

    async def test_vote_outside_the_four_levels_is_ignored(self):
        alice, bob = await self.join_both()
        await alice.send_json_to({'message': 'rate', 'note': 5, 'user': 'alice'})
        await alice.send_json_to({'message': 'rate', 'note': 0, 'user': 'alice'})
        await self.receive_all(alice)

        self.assertIsNone((await self.game()).player1_note)

    async def test_client_cannot_force_the_start(self):
        alice, bob = await self.join_both()
        await bob.send_json_to({'message': 'start'})

        self.assertEqual(await self.receive_all(alice), [])


#++++++++++++++++++++++++++++++++ Vues ++++++++++++++++++++++++++++++++#
class GameViewTests(TestCase):

    def setUp(self):
        self.alice = User.objects.create_user('alice', password='pw')
        self.bob = User.objects.create_user('bob', password='pw')
        self.carl = User.objects.create_user('carl', password='pw')
        self.client_alice = self.client_for(self.alice)
        self.client_bob = self.client_for(self.bob)
        self.client_carl = self.client_for(self.carl)

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def create_room(self, client):
        response = client.post('/findword/', {'action': 'CREATE'})
        return response.url

    def test_creator_can_reload_the_room_before_friend_joins(self):
        url = self.create_room(self.client_alice)
        self.assertEqual(self.client_alice.get(url).status_code, 200)
        self.assertEqual(self.client_alice.get(url).status_code, 200)

    def test_third_user_cannot_join_a_full_room(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)

        self.assertEqual(self.client_carl.get(url).status_code, 302)
        self.client_carl.post(url, {'action': 'FINDWORD'})
        self.assertFalse(GameModel.objects.get().in_game_state)

    def test_creating_a_room_keeps_other_players_waiting_rooms(self):
        carl_url = self.create_room(self.client_carl)
        self.client_carl.get(carl_url)
        self.create_room(self.client_alice)

        self.assertTrue(GameModel.objects.filter(player1='carl').exists())

    def test_round_is_started_once_when_both_players_submit(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)

        self.client_alice.post(url, {'action': 'FINDWORD'})
        word = GameModel.objects.get().word
        self.client_bob.post(url, {'action': 'FINDWORD'})

        game = GameModel.objects.get()
        self.assertTrue(game.in_game_state)
        self.assertEqual(game.word, word)

    def test_friendship_score_is_counted_once_per_round(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        self.client_alice.post(url, {'action': 'FINDWORD'})
        GameModel.objects.update(player1_text='mer bleue', player2_text='mer bleue')
        self.client_alice.post(url, {'action': 'RESULTS'})
        GameModel.objects.update(player1_note=4, player2_note=4)

        self.client_alice.post(url, {'action': 'FINDWORD'})
        self.client_bob.post(url, {'action': 'FINDWORD'})

        # "super" (4), bonus 0.35 par mot commun (2 mots) et +2 pour textes identiques
        self.assertAlmostEqual(FriendsModel.objects.get().score, (4 + 0.7 * 4 + 2) / 2)

    def test_displayed_points_are_the_points_added_to_the_friendship(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        self.client_alice.post(url, {'action': 'FINDWORD'})
        GameModel.objects.update(player1_text='mer bleue', player2_text='mer bleue')
        self.client_alice.post(url, {'action': 'RESULTS'})
        GameModel.objects.update(player1_note=4, player2_note=4)
        self.client_alice.post(url, {'action': 'FINDWORD'})

        added = FriendsModel.objects.get().score
        response = self.client_alice.get(url)
        self.assertAlmostEqual(response.context['score'], added)
        self.assertContains(response, '+ 4,4 points !')

    def test_using_the_round_word_is_penalised(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        self.client_alice.post(url, {'action': 'FINDWORD'})
        round_word = GameModel.objects.get().word
        GameModel.objects.update(player1_text=round_word, player2_text='autre chose')
        self.client_alice.post(url, {'action': 'RESULTS'})

        self.client_alice.post(url, {'action': 'FINDWORD'})

        self.assertEqual(GameModel.objects.get().score, -1)  # NO_POINTS
        self.assertEqual(FriendsModel.objects.get().score, 0)
        self.assertContains(self.client_alice.get(url), 'Pas de point cette manche')

    def test_room_page_has_four_vote_levels_and_no_raw_template_comment(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        GameModel.objects.update(note=3, player1_text='a', player2_text='b')

        html = self.client_alice.get(url).content.decode()
        self.assertIn('max="4"', html)
        for label in ('pas bien', 'neutre', 'bien', 'super'):
            self.assertIn(label, html)
        # Un commentaire {# #} sur plusieurs lignes s'affiche dans la page
        self.assertNotIn('{#', html)

    def test_old_five_level_notes_are_clamped(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        GameModel.objects.update(note=5, player1_note=5, player1_text='a', player2_text='b')

        response = self.client_alice.get(url)
        self.assertEqual(response.context['note'], 4)
        self.assertEqual(response.context['player_note'], 4)

    def test_room_page_shows_ready_states(self):
        url = self.create_room(self.client_alice)
        self.client_alice.get(url)
        self.client_bob.get(url)
        GameModel.objects.update(player2_ready=True)

        response = self.client_alice.get(url)
        self.assertTrue(response.context['player2_ready'])
        self.assertFalse(response.context['player1_ready'])


class AuthViewTests(TestCase):

    def setUp(self):
        User.objects.create_user('alice', password='pw')

    def test_login_does_not_redirect_to_external_site(self):
        response = self.client.post('/findword/login/?next=https://evil.example',
                                    {'username': 'alice', 'password': 'pw'})
        self.assertEqual(response.url, '/findword/')

    def test_login_redirects_to_room_after_login(self):
        response = self.client.post('/findword/login/?next=/findword/room/abc/',
                                    {'username': 'alice', 'password': 'pw'})
        self.assertEqual(response.url, '/findword/room/abc/')

    def test_anonymous_bug_report_redirects_to_login(self):
        response = self.client.post('/findword/bug_report/', {'titre': 't', 'bug': 'b'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(BugModel.objects.exists())
