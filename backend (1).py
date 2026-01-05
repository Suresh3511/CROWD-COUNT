from flask import Flask, jsonify, request, send_file, make_response, Response
import threading
import logging
import time
import csv
import io
import os
import json
import secrets
import cv2
from datetime import datetime
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from werkzeug.utils import secure_filename

app = Flask(__name__)
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

UPLOAD_FOLDER = 'uploaded_videos'
DATA_FILE = 'system_data.json'
ZONES_FILE = 'zones.json'
if not os.path.exists(UPLOAD_FOLDER): os.makedirs(UPLOAD_FOLDER)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

DEFAULT_USERS = {
    "admin": {"password": "admin123", "role": "admin"},
    "user": {"password": "user123", "role": "user"}
}

state = {
    "live": {
        "people": 0, "line_crossings": 0, "zone_occupancy": 0,
        "zones": {}, "camera_name": "System Active", "new_video_path": None, "is_recording": False
    },
    "settings": {
        "threshold": 5, "alert_active": False,
        "admin_email": "admin@example.com", "enable_alerts": False,
        "heatmap_enabled": False
    },
    "users": DEFAULT_USERS.copy(),
    "system_logs": [],
    "history_chart": {"labels": [], "values": []},
    "full_history": [],
    "camera_zones": []
}

SESSIONS = {} 

def save_data():
    try:
        data = { "settings": state["settings"], "users": state["users"], "system_logs": state["system_logs"][-100:] }
        with open(DATA_FILE, 'w') as f: json.dump(data, f)
    except: pass

def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r') as f:
                data = json.load(f)
                state["settings"].update(data.get("settings", {}))
                state["users"].update(data.get("users", DEFAULT_USERS))
                state["system_logs"] = data.get("system_logs", [])
        except: pass
    
    if os.path.exists(ZONES_FILE):
        try:
            with open(ZONES_FILE, 'r') as f:
                state["camera_zones"] = json.load(f)
        except: state["camera_zones"] = []

load_data()

def save_zones_to_file():
    try:
        with open(ZONES_FILE, 'w') as f:
            json.dump(state["camera_zones"], f, indent=4)
    except Exception as e: print(f"Error saving zones: {e}")

def log_event(user, action):
    state["system_logs"].insert(0, {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 
        "user": user, 
        "action": action
    })
    save_data()

outputFrame = None
frame_lock = threading.Lock()

def update_frame(frame):
    global outputFrame
    with frame_lock: outputFrame = frame.copy()

def generate_video():
    global outputFrame
    while True:
        with frame_lock:
            if outputFrame is None: continue
            (flag, encodedImage) = cv2.imencode(".jpg", outputFrame)
            if not flag: continue
        yield(b'--frame\r\n' b'Content-Type: image/jpeg\r\n\r\n' + bytearray(encodedImage) + b'\r\n')

def background_monitor():
    while True:
        time.sleep(5)
        ts = datetime.now().strftime("%H:%M:%S")
        state["history_chart"]["labels"].append(ts)
        state["history_chart"]["values"].append(state["live"]["people"])
        if len(state["history_chart"]["labels"]) > 20: 
            state["history_chart"]["labels"].pop(0)
            state["history_chart"]["values"].pop(0)
        
        snapshot = {
            "timestamp": ts, "date": datetime.now().strftime("%Y-%m-%d"),
            "camera": state["live"]["camera_name"], "total": state["live"]["people"],
            "line_crossings": state["live"]["line_crossings"], "zones": state["live"]["zones"].copy()
        }
        state["full_history"].insert(0, snapshot)
        if len(state["full_history"]) > 2000: state["full_history"].pop()

@app.after_request
def add_cors(resp):
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return resp

def check_auth(req): return SESSIONS.get(req.headers.get('Authorization'))

@app.route('/login', methods=['POST'])
def login():
    d = request.json
    u, p = d.get('username'), d.get('password')
    if u in state["users"] and state["users"][u]['password'] == p:
        token = secrets.token_hex(16)
        role = state["users"][u]['role']
        SESSIONS[token] = {"username": u, "role": role}
        log_event(u, "Logged In") 
        return jsonify({"status": "success", "token": token, "role": role, "username": u})
    return jsonify({"status": "error", "message": "Invalid Credentials"}), 401

@app.route('/logout', methods=['POST'])
def logout():
    d = request.json
    u = d.get('username')
    if u:
        log_event(u, "Logged Out") 
    return jsonify({"status": "success"})

@app.route('/register', methods=['POST'])
def register():
    d = request.json
    u, p, r = d.get('username'), d.get('password'), d.get('role', 'user')
    if u in state["users"]: return jsonify({"error": "Exists"}), 400
    state["users"][u] = {"password": p, "role": r}
    log_event("System", f"Registered {u}")
    save_data()
    return jsonify({"status": "success"})

@app.route('/upload_video', methods=['POST'])
def upload_video():
    if 'video' not in request.files: return jsonify({"error": "No file"}), 400
    file = request.files['video']
    if file.filename == '': return jsonify({"error": "No file"}), 400
    filename = secure_filename(file.filename)
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(path)
    state["live"]["new_video_path"] = path 
    return jsonify({"status": "success"})

@app.route('/get_data', methods=['GET'])
def get_data():
    return jsonify({"live": state["live"], "history": state["history_chart"], "settings": state["settings"]})

@app.route("/video_feed")
def video_feed():
    return Response(generate_video(), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route('/get_zones', methods=['GET'])
def get_zones():
    return jsonify(state["camera_zones"])

@app.route('/save_zones', methods=['POST'])
def save_zones_api():
    zones_data = request.json
    if zones_data:
        state["camera_zones"] = zones_data
        save_zones_to_file()
        log_event("System", "Zones Updated")
        return jsonify({"status": "success"})
    return jsonify({"error": "No data"}), 400

@app.route('/delete_zone', methods=['POST'])
def delete_zone_api():
    zone_id = request.json.get('id')
    state["camera_zones"] = [z for z in state["camera_zones"] if z['id'] != zone_id]
    save_zones_to_file()
    log_event("System", f"Deleted Zone {zone_id}")
    return jsonify({"status": "success"})


@app.route('/export/csv', methods=['GET'])
def export_csv():
    si = io.StringIO(); cw = csv.writer(si)
    cw.writerow(["Time", "Total", "Zones"])
    for r in state["full_history"]: cw.writerow([r["timestamp"], r["total"], str(r["zones"])])
    resp = make_response(si.getvalue())
    resp.headers["Content-Disposition"] = "attachment; filename=log.csv"
    resp.headers["Content-type"] = "text/csv"
    return resp

@app.route('/export/pdf', methods=['GET'])
def export_pdf():
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = [Paragraph("Crowd Report", getSampleStyleSheet()['Title'])]
    elements.append(Spacer(1, 20))
    data = [["Metric", "Value"], ["Peak", str(max([x['total'] for x in state['full_history']] or [0]))]]
    t = Table(data, colWidths=[200, 200])
    t.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,0), colors.grey), ('GRID', (0,0), (-1,-1), 1, colors.black)]))
    elements.append(t)
    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="report.pdf", mimetype='application/pdf')

@app.route('/update_settings', methods=['POST'])
def update_settings():
    u = check_auth(request)
    if not u: return jsonify({"error": "Auth"}), 403
    d = request.json
    if 'limit' in d: state["settings"]['threshold'] = int(d['limit'])
    if 'heatmap' in d: state["settings"]['heatmap_enabled'] = bool(d['heatmap'])
    save_data()
    return jsonify({"status": "success"})

@app.route('/get_users', methods=['GET'])
def get_users():
    if not check_auth(request): return jsonify({"error": "Auth"}), 401
    return jsonify([{"username": k, "role": v["role"]} for k,v in state["users"].items()])

@app.route('/delete_user', methods=['POST'])
def delete_user():
    u = check_auth(request)
    if not u or u['role'] != 'admin': return jsonify({"error": "Admin"}), 403
    target = request.json.get('username')
    if target in state["users"] and target != "admin": 
        del state["users"][target]
        save_data()
        return jsonify({"status": "success"})
    return jsonify({"error": "Failed"}), 400

@app.route('/get_logs', methods=['GET'])
def get_logs():
        return jsonify(state["system_logs"])

def start_server():
    t = threading.Thread(target=app.run, kwargs={"host": "0.0.0.0", "port": 5000, "debug": False, "use_reloader": False})
    t.daemon = True; t.start()
    threading.Thread(target=background_monitor, daemon=True).start()
    print("--- ✅ Backend API Started ---")