from channels.generic.websocket import AsyncWebsocketConsumer
import json
from asgiref.sync import sync_to_async
from .models import GameModel

MAX_PLAYERS = 2
MAX_TEXT_LENGTH = 100


class ChatConsumer(AsyncWebsocketConsumer):
    # Etat en mémoire, par salle (room_name -> ...)
    user_connections = {}
    ready_states = {}

    async def connect(self):
        self.room_name = self.scope['url_route']['kwargs']['room_name']
        self.room_group_name = 'chat_%s' % self.room_name
        self.user = self.scope['user']
        self.user_id = self.user.id
        self.joined = False

        if not self.user.is_authenticated:
            await self.close()
            return

        connections = ChatConsumer.user_connections.setdefault(self.room_name, set())
        ChatConsumer.ready_states.setdefault(self.room_name, {})

        print(f"User {self.user_id} attempting to connect to room {self.room_name}")
        print(f"Current connections in room {self.room_name}: {connections}")

        if self.user_id in connections:
            await self.accept()  # Accept the connection first
            await self.close(code=4001)  # Then close with a custom code
            return

        if len(connections) >= MAX_PLAYERS:
            await self.accept()
            await self.close(code=4000)
            return

        connections.add(self.user_id)
        self.joined = True
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        await self.accept()
        print(self.user.username, "connected to room", self.room_name)
        state = await self.set_ready_states(self.user.username)
        await self.broadcast_ready_state(self.user.username, state)

    async def disconnect(self, close_code):
        await self.leave_room()

    async def leave_room(self):
        # Seules les connexions réellement acceptées dans la salle libèrent leur place
        if not self.joined:
            return
        self.joined = False

        connections = ChatConsumer.user_connections.get(self.room_name)
        if connections is not None:
            connections.discard(self.user_id)
            ChatConsumer.ready_states.get(self.room_name, {}).pop(self.user_id, None)
            if not connections:
                ChatConsumer.user_connections.pop(self.room_name, None)
                ChatConsumer.ready_states.pop(self.room_name, None)

        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        # Prévient l'adversaire encore présent
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'player_left',
                'user': self.user.username
            }
        )
        print(f"User {self.user_id} disconnected from room {self.room_name}")

    async def receive(self, text_data):
        if not self.joined:
            return
        try:
            text_data_json = json.loads(text_data)
            message = text_data_json['message']
        except (ValueError, KeyError, TypeError):
            return
        print(f"User {self.user_id} sent message: {text_data_json}")
        username = self.user.username

        if message == "disconnect":
            await self.leave_room()
            await self.close()
            return

        if message == "ready_state":
            state = await self.str_bool_convert(text_data_json.get('state'))
            input_text = text_data_json.get('input_text') or ""
            if not isinstance(input_text, str):
                input_text = ""
            await self.update_player_text(input_text[:MAX_TEXT_LENGTH])
            ready_states = ChatConsumer.ready_states[self.room_name]
            ready_states[self.user_id] = state
            await self.set_new_ready_state(username, state)
            await self.broadcast_ready_state(username, state)

            if len(ready_states) == MAX_PLAYERS and all(ready_states.values()):
                await self.reset_ready_states()
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'chat_message',
                        'message': "start"
                    }
                )
            return

        if message == "connect":
            print('new user:', username, 'in room', self.room_name)
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'player_joined',
                    'user': username
                }
            )
            return

        if message == "rate":
            try:
                note = int(text_data_json.get('note'))
            except (TypeError, ValueError):
                return
            if 1 <= note <= 5:
                await self.rate(username, note)
            return

    async def chat_message(self, event):
        await self.send(text_data=json.dumps({
            'message': event['message']
        }))

    async def player_joined(self, event):
        await self.send(text_data=json.dumps({
            'message': "username",
            'user': event['user']
        }))

    async def player_left(self, event):
        await self.send(text_data=json.dumps({
            'message': "player_left",
            'user': event['user']
        }))

    async def ready_update(self, event):
        await self.send(text_data=json.dumps({
            'message': "ready_state",
            'user': event['user'],
            'state': event['state']
        }))

    async def broadcast_ready_state(self, username, state):
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'ready_update',
                'user': username,
                'state': bool(state)
            }
        )

    async def str_bool_convert(self, text_data):
        return text_data == "ready"

    async def reset_ready_states(self):
        ready_states = ChatConsumer.ready_states.get(self.room_name, {})
        for user_id in ready_states:
            ready_states[user_id] = False
        game = await sync_to_async(GameModel.objects.filter(room_name=self.room_name).first)()
        if game:
            game.player1_ready = False
            game.player2_ready = False
            await sync_to_async(game.save)(update_fields=['player1_ready', 'player2_ready'])

    async def set_ready_states(self, username):
        game = await sync_to_async(GameModel.objects.filter(room_name=self.room_name).first)()
        state = False
        if game:
            if username == game.player1:
                state = game.player1_ready
            elif username == game.player2:
                state = game.player2_ready
        ChatConsumer.ready_states[self.room_name][self.user_id] = state
        return state

    async def set_new_ready_state(self, user, state):
        game = await sync_to_async(GameModel.objects.filter(room_name=self.room_name).first)()
        if game:
            if user == game.player1:
                game.player1_ready = state
                await sync_to_async(game.save)(update_fields=['player1_ready'])
            elif user == game.player2:
                game.player2_ready = state
                await sync_to_async(game.save)(update_fields=['player2_ready'])

    async def rate(self, user, note):
        print('rating', user, 'with', note)
        game = await sync_to_async(GameModel.objects.filter(room_name=self.room_name).first)()
        if game:
            if game.player1 == user:
                game.player1_note = note
                await sync_to_async(game.save)(update_fields=['player1_note'])
            elif game.player2 == user:
                game.player2_note = note
                await sync_to_async(game.save)(update_fields=['player2_note'])

    async def update_player_text(self, input_text):
        game = await sync_to_async(GameModel.objects.filter(room_name=self.room_name).first)()
        username = self.user.username
        print('updating text for', username)
        if game and game.in_game_state:
            if game.player1 == username:
                game.player1_text = input_text
                await sync_to_async(game.save)(update_fields=['player1_text'])
            elif game.player2 == username:
                game.player2_text = input_text
                await sync_to_async(game.save)(update_fields=['player2_text'])
