# views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from . import models
from . import forms
from unidecode import unidecode
import csv, random, os, string
from django.db import transaction
from django.db.models import Q
from django.utils.http import url_has_allowed_host_and_scheme

class GameView(View):
    def __init__(self) -> None:
        self.words = self.open_csv()
        pass

    def get(self, request, room_name):
        if not self.check_room_exists(room_name):
            request.session['error'] = 'Game does not exist'
            return redirect('lobby')
        
        if self.update_name_player(room_name, request.user.username):
            game = models.GameModel.objects.filter(room_name=room_name).first()
            context = {
            'room_name': room_name,
            'word': game.word,
            'in_game_state': game.in_game_state,
            'player1': game.player1,
            'player2': game.player2,
            'player1_text': game.player1_text,
            'player2_text': game.player2_text,
            'note': clamp_note(game.note) if game.note else None,
            'player_text': game.player1_text if game.player1 == request.user.username else game.player2_text,
            'player_note': clamp_note(
                (game.player1_note if game.player1 == request.user.username else game.player2_note) or DEFAULT_NOTE
            ),
            'player_ready': game.player1_ready if game.player1 == request.user.username else game.player2_ready,
            'player1_ready': game.player1_ready,
            'player2_ready': game.player2_ready,
            # Points réellement ajoutés à l'amitié lors de la dernière manche
            # (NO_POINTS = manche notée mais aucun point : mot interdit, réponse vide…)
            'score': round(game.score, 2),
            'score_display': '{:g}'.format(round(game.score, 2)).replace('.', ','),
            'no_points': game.score == NO_POINTS,
            }
            if self.check_name_player(room_name, request.user.username):
                return render(request, 'room.html', context)
            else:
                request.session['error'] = 'You\'re not allowed to join this game'
                return redirect('lobby')
        else:
            request.session['error'] = 'You\'re not allowed to join this game'
            return redirect('lobby')

    def post(self, request, room_name):
        username = request.user.username
        action = request.POST.get('action')

        # Les deux joueurs soumettent le formulaire en même temps à la réception de "start" :
        # on verrouille la ligne pour que la manche ne soit lancée/notée qu'une seule fois.
        with transaction.atomic():
            game = models.GameModel.objects.select_for_update().filter(room_name=room_name).first()
            if game is None:
                request.session['error'] = 'Game does not exist'
                return redirect('lobby')
            if username not in (game.player1, game.player2):
                request.session['error'] = 'You\'re not allowed to join this game'
                return redirect('lobby')

            if action == "FINDWORD":
                if not game.in_game_state:
                    # La manche précédente est notée avec le mot sur lequel les joueurs ont écrit
                    previous_word = game.word
                    game.word = self.findword()
                    game.in_game_state = True
                    RateGame(username, game, previous_word)
                    game.save()

            elif action == "RESULTS":
                if game.in_game_state:
                    game.in_game_state = False
                    game.save(update_fields=['in_game_state'])

        return redirect('room', room_name=room_name)

    def open_csv(self):
        csv_path = "dictionary/fr/words.csv"
        full_path = os.path.join(os.path.dirname(__file__), csv_path)
        
        with open(full_path, encoding='utf-8') as f:
            reader = csv.reader(f)
            words = list(reader)
        return words

    def findword(self):
        word = random.choice(self.words)[0]
        print(word)
        return word
    
    def check_room_exists(self, room_name):
        return models.GameModel.objects.filter(room_name=room_name).exists()
    
    def update_name_player(self, room_name, username):
        game = models.GameModel.objects.filter(room_name=room_name).first()
        if game.player1 is None:
            game.player1 = username
            game.save()
            self.check_game_exists(game.player1, game.player2)
            return True
        elif game.player2 is None:
            if game.player1 != username:
                game.player2 = username
                game.save()
                self.check_game_exists(game.player1, game.player2)
            # Le créateur peut recharger la page en attendant son ami
            return True
        else:
            return True
        
    def check_name_player(self, room_name, username):
        game = models.GameModel.objects.filter(room_name=room_name).first()
        if game.player1 == username or game.player2 == username:
            return True
        return False
    
    def check_game_exists(self, player1, player2):
        if player1 and player2:
            games = models.GameModel.objects.filter(
                Q(player1=player1, player2=player2) | Q(player1=player2, player2=player1)
            ).order_by('-id')
            # On garde la partie la plus récente entre ces deux joueurs
            stale_ids = list(games.values_list('id', flat=True)[1:])
            if stale_ids:
                models.GameModel.objects.filter(id__in=stale_ids).delete()
    
# Echelle de vote : 1 = pas bien, 2 = neutre, 3 = bien, 4 = super
MIN_NOTE = 1
MAX_NOTE = 4
DEFAULT_NOTE = 2  # neutre

# Valeur de GameModel.score quand la manche a été notée sans rapporter de point
NO_POINTS = -1


def clamp_note(note):
    return max(MIN_NOTE, min(MAX_NOTE, int(note)))


class RateGame():
    def __init__(self, username, game, word):
        self.username = username
        self.game = game
        self.word = unidecode(word).lower()

        self.note: int = 0
        self.player1 = User.objects.filter(username=self.game.player1).first()
        self.player2 = User.objects.filter(username=self.game.player2).first()

        self.local_rating()
        self.first_rating()
        self.reset_player_text()

    def first_rating(self):
        if not self.game.player1_note or not self.game.player2_note:
            self.game.player1_note = DEFAULT_NOTE
            self.game.player2_note = DEFAULT_NOTE
            self.note = (self.game.player1_note + self.game.player2_note) // 2
            self.game.note = self.note
    
    def local_rating(self):
        if self.game.player1_note and self.game.player2_note and self.player1 and self.player2:
            # Les anciennes parties pouvaient contenir des notes sur 5
            self.note = (clamp_note(self.game.player1_note) + clamp_note(self.game.player2_note)) // 2
            self.game.note = self.note
            points = 0
            if self.game.note:
                if not self.check_relationship_exists():
                    self.create_relationship()
                points = self.friend_rating()
            # Le score affiché est exactement ce qui a été ajouté à l'amitié
            self.game.score = round(points, 2) if points else NO_POINTS
            print("note", self.note, self.username)
        else:
            return

    def check_relationship_exists(self):
        relation1 = models.FriendsModel.objects.filter(user1=self.player1, user2=self.player2)
        relation2 = models.FriendsModel.objects.filter(user1=self.player2, user2=self.player1)
        if relation1.exists() or relation2.exists():
            return True
        return False
    
    def create_relationship(self):
        models.FriendsModel.objects.create(user1=self.player1, user2=self.player2)

    def friend_rating(self):
        if models.FriendsModel.objects.filter(user1=self.player1, user2=self.player2).exists():
            relationship = models.FriendsModel.objects.filter(user1=self.player1, user2=self.player2).first()
        elif models.FriendsModel.objects.filter(user1=self.player2, user2=self.player1).exists():
            relationship = models.FriendsModel.objects.filter(user1=self.player2, user2=self.player1).first()
        else:
            print("Relationship does not exists")
            return 0
        if self.caclulate_score():
            points = self.note / 2
            relationship.score += points
            relationship.save()
            print("relationship", relationship.score)
            return points
        return 0

    def caclulate_score(self) -> bool:
        self.game.player1_text = self.game.player1_text or ""
        self.game.player2_text = self.game.player2_text or ""
        player1_text: list[str] = unidecode(self.game.player1_text).lower().split()
        player2_text: list[str] = unidecode(self.game.player2_text).lower().split()

        print("player1_text", player1_text, "player2_text", player2_text)

        if self.word in player1_text or self.word in player2_text:
            self.note = -1
            return False
        
        elif not self.game.player1_text or not self.game.player2_text:
            self.note = -1
            return False
        
        elif self.game.player1_text.isspace() or self.game.player2_text.isspace():
            self.note = -1
            return False
        
        elif unidecode(self.game.player1_text).lower() == self.word or unidecode(self.game.player2_text).lower() == self.word:
            self.note = -1
            return False
        
        else:
            total_bonus = 0
            if self.note <= 2:      # pas bien / neutre
                bonus = 0.2
            elif self.note == 3:    # bien
                bonus = 0.25
            else:                   # super
                bonus = 0.35

            for word in player1_text:
                if word in player2_text:
                    total_bonus += bonus
            
            self.note += total_bonus * self.note

            if player1_text == player2_text:
                self.note += len(player1_text)
            
            print("note", self.note, "AAAAAAAAAAAAAAAAAAAAAA", total_bonus, len(player1_text))
            return True
            
    def reset_player_text(self):
        self.game.player1_text = ""
        self.game.player2_text = ""
        
class LobbyView(View):
    def get(self, request):
        self.get_best_friend(request)
        error = request.session.pop('error', None)
        context = {
            'error': error,
            'best_friend': request.session.get('best_friend')
        }
        return render(request, 'lobby.html', context)
    
    def post(self, request):
        username = request.user.username
        action = request.POST.get('action')
        if action == 'CREATE':
            word = request.POST.get('word') or ''
            room_name = self.generate_random_url(10)
            while self.check_room_exists(room_name):
                room_name = self.generate_random_url(10)
            self.check_delete_game(username)
            game = models.GameModel.objects.create(word=word, room_name=room_name)
            if game:
                return redirect('room', room_name=room_name)
            else:
                request.session['error'] = 'Error creating game'
                return redirect('lobby')
        else:
            room_name = (request.POST.get('name') or '').strip()
            try:
                room_name = room_name.split('room/')[1].strip("/")
            except IndexError:
                pass
            game = models.GameModel.objects.filter(room_name=room_name).first()
            if game:
                return redirect('room', room_name=room_name)
            else:
                request.session['error'] = 'Error joining room'
                return redirect('lobby')
            
    def get_best_friend(self, request):
        if request.user.is_authenticated:
            best_friend = models.FriendsModel.objects.filter(
                Q(user1=request.user) | Q(user2=request.user)
            ).order_by('-score').first()
            
            if best_friend:
                request.session['best_friend'] = best_friend.user1.username if best_friend.user1 != request.user else best_friend.user2.username
            else:
                request.session['best_friend'] = None
        else:
            request.session['best_friend'] = None
    
    def generate_random_url(self, length):
        characters = string.ascii_letters + string.digits + '_'
        url = ''.join(random.choice(characters) for _ in range(length))
        return url
    
    def check_room_exists(self, room_name):
        return models.GameModel.objects.filter(room_name=room_name).exists()
    
    def check_delete_game(self, username):
        # Supprime uniquement les anciennes parties de ce joueur que personne n'a rejointes
        # (et non toutes les parties en attente de tous les joueurs)
        if username:
            models.GameModel.objects.filter(player1=username, player2=None).delete()
    
class RegisterView(View):
    def get(self, request):
        error = request.session.pop('error', None)
        return render(request, 'register.html', {'error': error})
    
    def post(self, request):
        if request.method == 'POST':
            username = request.POST['username']
            password = request.POST['password']
            confirm_password = request.POST['confirm_password']

            if password == confirm_password:
                if User.objects.filter(username=username).exists():
                    request.session['error'] = 'Username already exists'
                    return redirect('register')
                else:
                    user = User.objects.create_user(username=username, password=password)
                    user.save()
                    return redirect('login')
            else:
                request.session['error'] = 'Passwords do not match'
                return redirect('register')
        else:
            request.session['error'] = 'Invalid request'
            return redirect('register')
    
class LoginView(View):
    def get(self, request):
        if request.user.is_authenticated:
            return redirect('lobby')
        else:
            error = request.session.pop('error', None)
            return render(request, 'login.html', {'error': error})

    def post(self, request):
        if request.method == 'POST':
            username = request.POST['username']
            password = request.POST['password']

            user = authenticate(username=username, password=password)

            if user is not None:
                login(request, user)
                next_url = request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                    next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    return redirect(next_url)
                return redirect('lobby')
            else:
                request.session['error'] = 'Invalid credentials'
                return redirect('login')
            
def logout_user(request):
    if request.user.is_authenticated:
        logout(request)
    return redirect('lobby')

def safe_referer(request):
    referer = request.META.get('HTTP_REFERER')
    if referer and url_has_allowed_host_and_scheme(referer, allowed_hosts={request.get_host()}):
        return referer
    return 'lobby'

def bug_report(request):
    if not request.user.is_authenticated:
        return redirect('login')
    if request.method == 'POST':
        form = forms.BugForm(request.POST)
        if form.is_valid():
            bug = form.save(commit=False)
            bug.user = request.user
            bug.save()
    return redirect(safe_referer(request))

def friends(request):
    colors = ["blue", "red", "cyan", "green", "yellow", "purple", "pink", "dark-blue", "fuchsia", "dark-green", ""]
    friends = models.FriendsModel.objects.filter(
        Q(user1=request.user) | Q(user2=request.user)
    ).order_by('-score')
    for friend in friends:
        friend.color = random.choice(colors)
    return render(request, 'friends.html', {'friends': friends})

