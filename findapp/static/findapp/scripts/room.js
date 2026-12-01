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
const socketUrl = (window.location.protocol === 'https:' ? 'wss://' : 'ws://')
    + window.location.host
    + '/ws/findword/room/'
    + roomName
    + '/';

//+++++++++++++++++++++++++++++++ CONNEXION ++++++++++++++++++++++++++++++++//
// Le socket se reconnecte tout seul en cas de coupure (réseau, redémarrage du serveur…)
let chatSocket = null;
let reconnectDelay = 1000;
let leavingPage = false;

function showConnectionBanner(visible) {
    let banner = document.getElementById('connection-banner');
    if (!banner) {
        banner = document.createElement('div');
        banner.id = 'connection-banner';
        banner.className = 'connection-banner';
        banner.setAttribute('role', 'status');
        banner.textContent = 'Connexion au serveur perdue, reconnexion…';
        document.body.appendChild(banner);
    }
    banner.classList.toggle('is-visible', visible);
}

// Envoie un message ; renvoie false (et prévient le joueur) si la connexion est coupée
function sendMessage(payload) {
    if (!chatSocket || chatSocket.readyState !== WebSocket.OPEN) {
        showConnectionBanner(true);
        return false;
    }
    chatSocket.send(JSON.stringify(payload));
    return true;
}

function connectSocket() {
    chatSocket = new WebSocket(socketUrl);

    chatSocket.onopen = function() {
        reconnectDelay = 1000;
        showConnectionBanner(false);
        sendMessage({ 'message': 'connect', 'user': myUsername });
    };

    chatSocket.onmessage = function(e) {
        const data = JSON.parse(e.data);

        if (data.message === 'start') {
            leavingPage = true;
            document.getElementById('find-word-form').submit();
        }

        // La page affiche-t-elle encore la bonne phase ? Sinon on la recharge.
        if (data.message === 'sync') {
            const pageInGame = document.getElementById('action').value === 'RESULTS';
            if (data.in_game !== pageInGame) {
                leavingPage = true;
                window.location.reload();
            }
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

    chatSocket.onclose = function(e) {
        if (e.code === 4000) {
            window.alert('La partie est pleine. Retour au lobby…');
            window.location.href = '/findword/lobby/';
        } else if (e.code === 4001) {
            // Une connexion plus récente (autre onglet) a pris le relais
            if (!leavingPage) {
                window.alert('Cette partie est ouverte dans un autre onglet.');
                window.location.href = '/findword/lobby/';
            }
        } else if (e.code === 4003) {
            window.location.href = '/findword/lobby/';
        } else if (!leavingPage) {
            console.error('Chat socket closed unexpectedly', e.code);
            showConnectionBanner(true);
            setTimeout(connectSocket, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 10000);
        }
    };
}

connectSocket();

// Déconnexion propre quand on quitte la page
window.addEventListener('beforeunload', function() {
    leavingPage = true;
    if (chatSocket && chatSocket.readyState === WebSocket.OPEN) {
        chatSocket.send(JSON.stringify({ 'message': 'disconnect' }));
    }
});


//+++++++++++++++++++++++++++++++++++ SENDER +++++++++++++++++++++++++++++++++++//
// Gestionnaire d'événement pour le bouton "Ready"
document.querySelector('#ready-button').onclick = function(e) {
    e.preventDefault();
    const input_text = document.getElementById('input-text').value;
    const input_action = document.getElementById('action').value;
    const button = e.currentTarget;
    const isReady = !button.classList.contains('is-ready');

    // On ne change l'affichage que si le serveur a bien reçu l'information
    const sent = sendMessage({
        'message': 'ready_state',
        'state': isReady ? 'ready' : 'notready',
        'user': myUsername,
        'input_text': input_text
    });
    if (!sent) return;

    button.classList.toggle('is-ready', isReady);
    button.querySelector('.ready-label').textContent = isReady ? 'prêt' : 'pas prêt';
    if (input_action === 'RESULTS') {
        document.getElementById('input-text').disabled = isReady;
    }
    setPlayerReady(myUsername, isReady);
};

// Gestionnaire d'événement pour le changement de valeur de l'input
document.querySelector('#rating-slider').addEventListener('input', function(e) {
    sendMessage({
        'message': 'rate',
        'note': e.target.value,
        'user': myUsername
    });
});
