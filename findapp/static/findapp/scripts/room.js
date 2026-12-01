//+++++++++++++++++++++++++++++ EXPRESSION REGULIÈRE +++++++++++++++++++++++++++++//

function filterInput(input) {
    // Expression régulière pour autoriser uniquement les lettres, les chiffres, les caractères accentués, les tirets, les apostrophes, les accents circonflexes et les guillemets
    const regex = /[^\p{L}\p{N}\-'\s^¨]/gu;
    input.value = input.value.replace(regex, '');
}


//+++++++++++++++++++++++++++++++++++ TOOLTIP +++++++++++++++++++++++++++++++++++//
function showTooltipImage(rangeInput) {
    const tooltipImage = document.getElementById('tooltip-image');
    const tooltipImageContainer = document.getElementById('tooltip-image-container');

    // Définir les images pour chaque palier
    const images = {
        1: '/static/findapp/images/fish/note-1.svg',
        2: '/static/findapp/images/fish/note-2.svg',
        3: '/static/findapp/images/fish/note-3.svg',
        4: '/static/findapp/images/fish/note-4.svg',
        5: '/static/findapp/images/fish/note-5.svg'
    };

    // Obtenir la valeur actuelle du range
    const value = rangeInput.value;

    // Définir la source de l'image en fonction de la valeur
    tooltipImage.src = images[value];

    // Afficher l'image
    tooltipImage.style.display = 'block';

    // Masquer l'image après un court délai (2 secondes sans bouger le curseur)
    clearTimeout(tooltipTimeout);
    tooltipTimeout = setTimeout(() => {
        tooltipImage.style.display = 'none';
    }, 2000);
}
let tooltipTimeout = null;

//+++++++++++++++++++++++++++++++++ JOUEURS +++++++++++++++++++++++++++++++++//
const myUsername = document.getElementById('username').value.trim();

// Retrouve le conteneur (poisson) d'un joueur par son pseudo
function findPlayerContainer(user) {
    return Array.from(document.querySelectorAll('.player-container'))
        .find(container => container.dataset.player === user);
}

function setPlayerReady(user, isReady) {
    if (!findPlayerContainer(user)) setPlayerPresent(user);
    const container = findPlayerContainer(user);
    if (!container) return;
    container.classList.remove('is-away', 'is-empty');
    container.classList.toggle('is-ready', isReady);
}

function setPlayerAway(user) {
    const container = findPlayerContainer(user);
    if (!container) return;
    container.classList.remove('is-ready');
    container.classList.add('is-away');
}

// Un joueur vient d'arriver : on remplit la place vide si besoin
function setPlayerPresent(user) {
    let container = findPlayerContainer(user);
    if (!container) {
        container = document.querySelector('.player-container.is-empty');
        if (!container) return;
        container.dataset.player = user;
        container.querySelector('.fancy').textContent = user;
    }
    container.classList.remove('is-away', 'is-empty');
}

const roomName = JSON.parse(document.getElementById('room-name').textContent);

const chatSocket = new WebSocket(
    (window.location.protocol === 'https:' ? 'wss://' : 'ws://')
    + window.location.host
    + '/ws/findword/room/'
    + roomName
    + '/'
);

console.log(chatSocket);


//+++++++++++++++++++++++++++++++++++ RECEIVER +++++++++++++++++++++++++++++++++++//
chatSocket.onmessage = function(e) {
    const data = JSON.parse(e.data);
    console.log(data);
    
    if (data.message === 'start') {
        document.getElementById('find-word-form').submit();
    }

    if (data.message === 'ready_state') {
        setPlayerReady(data.user, data.state === true);
    }

    if (data.message === 'username') {
        setPlayerPresent(data.user);
    }

    if (data.message === 'player_left' && data.user !== myUsername) {
        setPlayerAway(data.user);
    }
};


//+++++++++++++++++++++++++++++++++++ HANDLER +++++++++++++++++++++++++++++++++++//
chatSocket.onclose = function(e) {
    if (e.code === 4000) {
        window.location.href = '/findword/lobby/';
        window.alert('Room is full. Redirecting to lobby...');
    } else if (e.code === 4001) {
        window.location.href = '/findword/lobby/';
        window.alert('You are already in the room. Redirecting to lobby...');
    } else {
        console.error('Chat socket closed unexpectedly');
    }
};

// Gestionnaire d'événement beforeunload pour gérer la déconnexion propre
window.addEventListener('beforeunload', function(event) {
    if (chatSocket.readyState === WebSocket.OPEN) {
        chatSocket.send(JSON.stringify({ 'message': 'disconnect' }));
    }
});

// when page loads send a message to the server
chatSocket.onopen = function(e) {
    const username = myUsername;
    chatSocket.send(JSON.stringify({ 
        'message': 'connect',
        'user': username
    }));
};


//+++++++++++++++++++++++++++++++++++ SENDER +++++++++++++++++++++++++++++++++++//
// Gestionnaire d'événement pour le bouton "Ready"
document.querySelector('#ready-button').onclick = function(e) {
    e.preventDefault();
    const username = myUsername;
    const input_text = document.getElementById('input-text').value;
    const input_action = document.getElementById('action').value;
    const button = e.currentTarget;
    const isReady = !button.classList.contains('is-ready');
    const state = isReady ? 'ready' : 'notready';
    button.classList.toggle('is-ready', isReady);
    button.querySelector('.ready-label').textContent = isReady ? 'prêt' : 'pas prêt';
    if (input_action === 'RESULTS') {
        document.getElementById('input-text').disabled = isReady;
    }
    setPlayerReady(username, isReady);
    chatSocket.send(JSON.stringify({
        'message': 'ready_state',
        'state': state,
        'user': username,
        'input_text': input_text
    }));
};

// Gestionnaire d'événement pour le changement de valeur de l'input
document.querySelector('#rating-slider').addEventListener('input', function(e) {
    const username = myUsername;
    const value = e.target.value;
    console.log(value);
    chatSocket.send(JSON.stringify({
        'message': 'rate',
        'note': value,
        'user': username
    }));
});