from flask import Flask, request, jsonify
from flask_pymongo import PyMongo
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from flask_cors import CORS
from datetime import timedelta, datetime, timezone
import os
from bson import ObjectId
from codex_review import review_api

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": ["http://localhost:3000", "http://localhost:5173", "http://localhost:5174"]}})

app.config["MONGO_URI"] = os.environ.get("MONGO_URI", "mongodb://localhost:27017/llb_mini")
secret = os.environ.get("JWT_SECRET_KEY", "")
if not secret.strip() or len(secret.encode("utf-8")) < 32:
    raise RuntimeError("JWT_SECRET_KEY must contain at least 32 UTF-8 bytes")
app.config["JWT_SECRET_KEY"] = secret
app.config["JWT_ALGORITHM"] = "HS256"
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=24)

mongo = PyMongo(app)
jwt = JWTManager(app)
app.register_blueprint(review_api)

@app.route('/api/auth/health', methods=['GET'])
def health():
    return jsonify({
        "status": "healthy",
        "service": "Legal Document Analyzer Auth Service",
        "version": "1.0.0"
    }), 200

@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not all(isinstance(data.get(field), str) for field in ('username', 'email', 'password')):
        return jsonify({"error": "Missing required fields"}), 400
    username = data['username'].strip()
    email = data['email'].strip()
    password = data['password']

    if not username or not email or not password:
        return jsonify({"error": "Missing required fields"}), 400

    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    if mongo.db.users.find_one({"$or": [{"username": username}, {"email": email}]}):
        return jsonify({"error": "Username or email already exists"}), 409

    new_user = {
        "username": username,
        "email": email,
        "password_hash": generate_password_hash(password)
    }
    
    result = mongo.db.users.insert_one(new_user)
    
    access_token = create_access_token(identity=str(result.inserted_id))
    
    return jsonify({
        "message": "User registered successfully",
        "token": access_token,
        "user": {"id": str(result.inserted_id), "username": username, "email": email}
    }), 201

@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not all(isinstance(data.get(field), str) for field in ('username', 'password')):
        return jsonify({"error": "Username and password are required"}), 400
    username = data['username'].strip()
    password = data['password']

    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400

    user = mongo.db.users.find_one({"username": username})

    if not user or not check_password_hash(user['password_hash'], password):
        return jsonify({"error": "Invalid username or password"}), 401

    access_token = create_access_token(identity=str(user['_id']))
    
    return jsonify({
        "token": access_token,
        "user": {"id": str(user['_id']), "username": user['username'], "email": user['email']}
    }), 200

@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def get_user():
    current_user_id = get_jwt_identity()
    user = mongo.db.users.find_one({"_id": ObjectId(current_user_id)})
    
    if not user:
        return jsonify({"error": "User not found"}), 404
        
    return jsonify({
        "user": {"id": str(user['_id']), "username": user['username'], "email": user['email']}
    }), 200

@app.route('/api/analyses', methods=['POST'])
@jwt_required()
def save_analysis():
    current_user_id = get_jwt_identity()
    data = request.get_json(silent=True)
    
    if not data or not isinstance(data, dict):
        return jsonify({"error": "No analysis data provided"}), 400
        
    analysis_record = {
        "user_id": ObjectId(current_user_id),
        "file_name": data.get("fileName", "Unknown"),
        "document_size": data.get("document_length", 0),
        "analysis_data": data,
        "created_at": datetime.now(timezone.utc)
    }
    
    result = mongo.db.analyses.insert_one(analysis_record)
    return jsonify({"message": "Analysis saved successfully", "id": str(result.inserted_id)}), 201

@app.route('/api/analyses', methods=['GET'])
@jwt_required()
def get_analyses():
    current_user_id = get_jwt_identity()
    analyses = mongo.db.analyses.find({"user_id": ObjectId(current_user_id)}).sort("created_at", -1)
    
    result = []
    for a in analyses:
        result.append({
            "id": str(a['_id']),
            "file_name": a.get("file_name"),
            "document_size": a.get("document_size"),
            "created_at": a.get("created_at")
        })
        
    return jsonify({"analyses": result}), 200

if __name__ == '__main__':
    app.run(host=os.environ.get("AUTH_HOST", "127.0.0.1"),
            port=int(os.environ.get("AUTH_PORT", "5001")),
            debug=os.environ.get("FLASK_DEBUG") == "1")
