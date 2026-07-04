import sqlite3
import os
import time
import hashlib
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO, emit

app = Flask(__name__)
app.config['SECRET_KEY'] = 'azra_asrin_ask_app_2024'
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*", ping_timeout=60, ping_interval=25)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ask_app.db')
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            display_name TEXT NOT NULL,
            avatar TEXT,
            xp INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            badges TEXT DEFAULT '[]',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS friendships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (sender_id) REFERENCES users(id),
            FOREIGN KEY (receiver_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE NOT NULL,
            latitude REAL,
            longitude REAL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            photo_data TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    ''')
    conn.commit()
    conn.close()

init_db()

# ===== SOCKET.IO =====
online_users = {}

@socketio.on('connect')
def handle_connect():
    pass

@socketio.on('user_online')
def handle_online(data):
    username = data.get('username')
    if username:
        online_users[username] = {'sid': request.sid, 'since': time.time()}
        conn = get_db()
        conn.execute('UPDATE users SET last_seen = ? WHERE username = ?', (time.strftime('%Y-%m-%d %H:%M:%S'), username))
        conn.commit()
        conn.close()

@socketio.on('disconnect')
def handle_disconnect():
    for username, info in list(online_users.items()):
        if info['sid'] == request.sid:
            del online_users[username]
            break

@socketio.on('share_location')
def handle_share_location(data):
    username = data.get('username')
    lat = data.get('lat')
    lng = data.get('lng')
    if username and lat is not None and lng is not None:
        conn = get_db()
        user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
        if user:
            conn.execute('''INSERT INTO locations (user_id, latitude, longitude, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET latitude=excluded.latitude, longitude=excluded.longitude, updated_at=excluded.updated_at''',
                (user['id'], lat, lng, time.strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()
            # Send to all friends of this user
            friends = conn.execute('''SELECT u.username FROM users u
                JOIN friendships f ON (f.sender_id = u.id OR f.receiver_id = u.id)
                WHERE (f.sender_id = ? OR f.receiver_id = ?) AND f.status = 'accepted' AND u.id != ?''',
                (user['id'], user['id'], user['id'])).fetchall()
            conn.close()
            for friend in friends:
                if friend['username'] in online_users:
                    emit('friend_location', {
                        'username': username,
                        'display_name': data.get('display_name', username),
                        'lat': lat,
                        'lng': lng,
                        'time': time.strftime('%H:%M:%S')
                    }, to=online_users[friend['username']]['sid'])

# ===== AUTH =====
@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    password = data.get('password', '')
    display_name = data.get('display_name', '').strip()

    if not username or not password or not display_name:
        return jsonify({'error': 'Tüm alanları doldurun'}), 400
    if len(username) < 3:
        return jsonify({'error': 'Kullanıcı adı en az 3 karakter'}), 400
    if len(password) < 4:
        return jsonify({'error': 'Şifre en az 4 karakter'}), 400

    conn = get_db()
    existing = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if existing:
        conn.close()
        return jsonify({'error': 'Bu kullanıcı adı zaten alınmış'}), 400

    hashed_pw = hashlib.sha256(password.encode()).hexdigest()
    conn.execute('INSERT INTO users (username, password, display_name) VALUES (?, ?, ?)',
                 (username, hashed_pw, display_name))
    conn.commit()
    user = conn.execute('SELECT id, username, display_name, xp, level, badges, created_at FROM users WHERE username = ?',
                        (username,)).fetchone()
    conn.close()
    return jsonify({
        'id': user['id'], 'username': user['username'], 'display_name': user['display_name'],
        'xp': user['xp'], 'level': user['level'], 'badges': user['badges'],
        'created_at': user['created_at']
    })

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    password = data.get('password', '')
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
    if not user or user['password'] != hashlib.sha256(password.encode()).hexdigest():
        conn.close()
        return jsonify({'error': 'Kullanıcı adı veya şifre hatalı'}), 401
    conn.close()
    return jsonify({
        'id': user['id'], 'username': user['username'], 'display_name': user['display_name'],
        'xp': user['xp'], 'level': user['level'], 'badges': user['badges'],
        'created_at': user['created_at'], 'avatar': user['avatar']
    })

@app.route('/api/users/search', methods=['GET'])
def search_users():
    q = request.args.get('q', '').strip().lower()
    username = request.args.get('username', '').strip().lower()
    if not q or len(q) < 1:
        return jsonify([])
    conn = get_db()
    users = conn.execute('''SELECT id, username, display_name FROM users
        WHERE (username LIKE ? OR display_name LIKE ?) AND username != ? LIMIT 10''',
        (f'%{q}%', f'%{q}%', username)).fetchall()
    conn.close()
    return jsonify([{'id': u['id'], 'username': u['username'], 'display_name': u['display_name']} for u in users])

# ===== FRIENDS =====
@app.route('/api/friend-request', methods=['POST'])
def send_friend_request():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    friend_username = data.get('friend_username', '').strip().lower()
    if username == friend_username:
        return jsonify({'error': 'Kendine arkadaşlık isteği gönderemezsin'}), 400
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    friend = conn.execute('SELECT id FROM users WHERE username = ?', (friend_username,)).fetchone()
    if not user or not friend:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    existing = conn.execute('''SELECT id, status FROM friendships
        WHERE (sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)''',
        (user['id'], friend['id'], friend['id'], user['id'])).fetchone()
    if existing:
        conn.close()
        if existing['status'] == 'accepted':
            return jsonify({'error': 'Zaten arkadaşsınız'}), 400
        elif existing['status'] == 'pending':
            return jsonify({'error': 'Zaten bekleyen bir istek var'}), 400
    conn.execute('INSERT INTO friendships (sender_id, receiver_id) VALUES (?, ?)',
                 (user['id'], friend['id']))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Arkadaşlık isteği gönderildi'})

@app.route('/api/friend-request/respond', methods=['POST'])
def respond_friend_request():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    friend_username = data.get('friend_username', '').strip().lower()
    action = data.get('action')  # 'accept' or 'reject'
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    friend = conn.execute('SELECT id FROM users WHERE username = ?', (friend_username,)).fetchone()
    if not user or not friend:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    req = conn.execute('''SELECT id FROM friendships
        WHERE sender_id = ? AND receiver_id = ? AND status = 'pending' LIMIT 1''',
        (friend['id'], user['id'])).fetchone()
    if not req:
        conn.close()
        return jsonify({'error': 'Bekleyen istek bulunamadı'}), 404
    new_status = 'accepted' if action == 'accept' else 'rejected'
    conn.execute('UPDATE friendships SET status = ? WHERE id = ?', (new_status, req['id']))
    conn.commit()
    conn.close()
    return jsonify({'message': f'İstek {("kabul edildi" if action == "accept" else "reddedildi")}'})

@app.route('/api/friends', methods=['GET'])
def get_friends():
    username = request.args.get('username', '').strip().lower()
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify([])
    friends = conn.execute('''SELECT u.id, u.username, u.display_name, u.last_seen FROM users u
        JOIN friendships f ON (f.sender_id = u.id OR f.receiver_id = u.id)
        WHERE (f.sender_id = ? OR f.receiver_id = ?) AND f.status = 'accepted' AND u.id != ?''',
        (user['id'], user['id'], user['id'])).fetchall()
    conn.close()
    return jsonify([{
        'id': f['id'], 'username': f['username'], 'display_name': f['display_name'],
        'last_seen': f['last_seen'], 'online': f['username'] in online_users
    } for f in friends])

@app.route('/api/friend-requests', methods=['GET'])
def get_friend_requests():
    username = request.args.get('username', '').strip().lower()
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify([])
    requests = conn.execute('''SELECT u.id, u.username, u.display_name FROM users u
        JOIN friendships f ON f.sender_id = u.id
        WHERE f.receiver_id = ? AND f.status = 'pending' ORDER BY f.created_at DESC''',
        (user['id'],)).fetchall()
    conn.close()
    return jsonify([{'id': r['id'], 'username': r['username'], 'display_name': r['display_name']} for r in requests])

@app.route('/api/sent-requests', methods=['GET'])
def get_sent_requests():
    username = request.args.get('username', '').strip().lower()
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify([])
    sent = conn.execute('''SELECT u.id, u.username, u.display_name FROM users u
        JOIN friendships f ON f.receiver_id = u.id
        WHERE f.sender_id = ? AND f.status = 'pending' ORDER BY f.created_at DESC''',
        (user['id'],)).fetchall()
    conn.close()
    return jsonify([{'id': r['id'], 'username': r['username'], 'display_name': r['display_name']} for r in sent])

# ===== LOCATION =====
@app.route('/api/location/update', methods=['POST'])
def update_location():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    lat = data.get('latitude')
    lng = data.get('longitude')
    if not username or lat is None or lng is None:
        return jsonify({'error': 'Geçersiz veri'}), 400
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    conn.execute('''INSERT INTO locations (user_id, latitude, longitude, updated_at)
        VALUES (?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE
        SET latitude=excluded.latitude, longitude=excluded.longitude, updated_at=excluded.updated_at''',
        (user['id'], lat, lng, time.strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Konum güncellendi'})

@app.route('/api/location/<friend_username>', methods=['GET'])
def get_friend_location(friend_username):
    username = request.args.get('username', '').strip().lower()
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    friend = conn.execute('SELECT id, username, display_name, last_seen FROM users WHERE username = ?',
                          (friend_username.strip().lower(),)).fetchone()
    if not user or not friend:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    # Check friendship
    friendship = conn.execute('''SELECT id FROM friendships WHERE
        ((sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)) AND status = 'accepted' LIMIT 1''',
        (user['id'], friend['id'], friend['id'], user['id'])).fetchone()
    if not friendship:
        conn.close()
        return jsonify({'error': 'Arkadaş değilsiniz'}), 403
    loc = conn.execute('SELECT * FROM locations WHERE user_id = ?', (friend['id'],)).fetchone()
    conn.close()
    if not loc:
        return jsonify({'location': None, 'online': friend['username'] in online_users, 'display_name': friend['display_name'], 'last_seen': friend['last_seen']})
    return jsonify({
        'location': {'lat': loc['latitude'], 'lng': loc['longitude']},
        'updated_at': loc['updated_at'],
        'online': friend['username'] in online_users,
        'display_name': friend['display_name'],
        'last_seen': friend['last_seen']
    })

# ===== SYNC (for photos, xp, level) =====
@app.route('/api/sync', methods=['POST'])
def sync_data():
    data = request.get_json()
    username = data.get('username', '').strip().lower()
    xp = data.get('xp')
    level = data.get('level')
    badges = data.get('badges')
    photos = data.get('photos', [])
    avatar = data.get('avatar')

    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404

    updates = []
    params = []
    if xp is not None:
        updates.append('xp = ?')
        params.append(xp)
    if level is not None:
        updates.append('level = ?')
        params.append(level)
    if badges is not None:
        updates.append('badges = ?')
        params.append(badges)
    if avatar is not None:
        updates.append('avatar = ?')
        params.append(avatar)
    if updates:
        params.append(user['id'])
        conn.execute(f'UPDATE users SET {", ".join(updates)} WHERE id = ?', params)

    # Save photos
    if photos:
        existing = conn.execute('SELECT photo_data FROM photos WHERE user_id = ?', (user['id'],)).fetchall()
        existing_set = set(p['photo_data'] for p in existing)
        for p in photos:
            src = p.get('src', p.get('photo_data', ''))
            if src and src not in existing_set:
                conn.execute('INSERT INTO photos (user_id, photo_data) VALUES (?, ?)', (user['id'], src))
                existing_set.add(src)

    conn.commit()
    conn.close()
    return jsonify({'message': 'Veriler senkronize edildi'})

@app.route('/api/sync/pull', methods=['GET'])
def pull_sync():
    username = request.args.get('username', '').strip().lower()
    conn = get_db()
    user = conn.execute('SELECT id, xp, level, badges, avatar FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    photos = conn.execute('SELECT photo_data FROM photos WHERE user_id = ? ORDER BY id DESC', (user['id'],)).fetchall()
    conn.close()
    import json
    return jsonify({
        'xp': user['xp'], 'level': user['level'],
        'badges': json.loads(user['badges']) if user['badges'] else [],
        'avatar': user['avatar'],
        'photos': [p['photo_data'] for p in photos]
    })

@app.route('/api/server-info')
def server_info():
    import socket
    hostname = socket.gethostname()
    ips = []
    try:
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if ip.startswith('192.') or ip.startswith('10.') or ip.startswith('172.'):
                ips.append(ip)
    except:
        ips.append('127.0.0.1')
    return jsonify({'hostname': hostname, 'ips': ips, 'port': request.host.split(':')[1] if ':' in request.host else '5000'})

@app.route('/api/profile/<username>', methods=['GET'])
def get_profile(username):
    conn = get_db()
    user = conn.execute('SELECT id, username, display_name, xp, level, created_at, last_seen FROM users WHERE username = ?',
                        (username.strip().lower(),)).fetchone()
    conn.close()
    if not user:
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    return jsonify({
        'id': user['id'], 'username': user['username'], 'display_name': user['display_name'],
        'xp': user['xp'], 'level': user['level'],
        'created_at': user['created_at'], 'last_seen': user['last_seen'],
        'online': user['username'] in online_users
    })

# ===== SERVE HTML =====
@app.route('/')
def serve_index():
    return send_from_directory(BASE_DIR, 'ask_app.html')

@app.route('/<path:filename>')
def serve_static(filename):
    if filename in ['ask_app.html', 'ask_app.py']:
        return send_from_directory(BASE_DIR, filename)
    allowed = ['manifest.json', 'sw.js', 'icon-192.png', 'icon-512.png', 'icon.ico']
    if filename in allowed:
        return send_from_directory(BASE_DIR, filename)
    return send_from_directory(BASE_DIR, 'ask_app.html')

# ===== MAIN =====
def run_server(port=None):
    if port is None:
        port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('HOST', '0.0.0.0')
    print(f"OZEL UYGULAMAM baslatildi: http://{host}:{port}")
    socketio.run(app, host=host, port=port, debug=False, allow_unsafe_werkzeug=True, log_output=False)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print("""
+------------------------------------+
| OZEL UYGULAMAM - SUNUCU            |
| Asrin & Azra                       |
|                                    |
| http://localhost:""" + str(port) + """                |
+------------------------------------+
    """)
    run_server(port)
