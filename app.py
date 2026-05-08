import os
from dotenv import load_dotenv
load_dotenv()

from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from pymongo import MongoClient
from bson.objectid import ObjectId
from datetime import datetime, timedelta
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
import threading


app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
app.permanent_session_lifetime = timedelta(days=1)

client = MongoClient("mongodb://localhost:27017/")
db = client["hospital_db"]
children_collection = db["children"]
vaccines_collection = db["vaccines"]


TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM = os.getenv("TWILIO_FROM")
VERIFIED_NUMBER = os.getenv("VERIFIED_NUMBER")


twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

USER = {"username": "Velvizhi", "password": "Velu123"}

@app.route("/")
def home():
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        if username == USER["username"] and password == USER["password"]:
            session.permanent = True
            session["user"] = username
            return redirect(url_for("dashboard"))
        return render_template("login.html", error="Invalid Username or Password")
    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    if "user" in session:
        return render_template("dashboard.html", user=session["user"])
    return redirect(url_for("login"))

@app.route("/child_register", methods=["GET", "POST"])
def child_register():
    if "user" not in session:
        return redirect(url_for("login"))
    if request.method == "POST":
        child_data = {
            "child_name": request.form["child_name"],
            "dob": request.form["dob"],
            "age": int(request.form["age"]),
            "gender": request.form["gender"],
            "weight": float(request.form["weight"]),
            "height": float(request.form["height"]),
            "parent_name": request.form["parent_name"],
            "relation": request.form["relation"],
            "phone": request.form["phone"]
        }
        children_collection.insert_one(child_data)
        return redirect(url_for("child_records"))
    return render_template("child_register.html")

@app.route("/child_records")
def child_records():
    if "user" not in session:
        return redirect(url_for("login"))
    children = list(children_collection.find())
    return render_template("child_records.html", children=children)

@app.route("/update_child/<id>", methods=["POST"])
def update_child(id):
    children_collection.update_one(
        {"_id": ObjectId(id)},
        {"$set": {
            "child_name": request.form["child_name"],
            "age": int(request.form["age"]),
            "gender": request.form["gender"],
            "parent_name": request.form["parent_name"]
        }}
    )
    return redirect(url_for("child_records"))

@app.route("/delete_child/<id>")
def delete_child(id):
    if "user" not in session:
        return redirect(url_for("login"))
    children_collection.delete_one({"_id": ObjectId(id)})
    return redirect(url_for("child_records"))

@app.route("/vaccine_info", methods=["GET", "POST"])
def vaccine_info():
    if "user" not in session:
        return redirect(url_for("login"))
    children = list(children_collection.find())
    if request.method == "POST":
        child_id = request.form["child_id"]
        vaccine_name = request.form["vaccine_name"]
        date_given = datetime.strptime(request.form["date_given"], "%Y-%m-%d")
        next_due = datetime.strptime(request.form["next_due"], "%Y-%m-%d")
        purpose = request.form["purpose"]
        vaccine_data = {
            "child_id": ObjectId(child_id),
            "vaccine_name": vaccine_name,
            "date_given": date_given.strftime("%Y-%m-%d"),
            "next_due": next_due.strftime("%Y-%m-%d"),
            "purpose": purpose
        }
        vaccines_collection.insert_one(vaccine_data)
        return redirect(url_for("vaccine_history"))
    return render_template("vaccine_info.html", children=children)

@app.route("/vaccine_history")
def vaccine_history():
    if "user" not in session:
        return redirect(url_for("login"))
    records = list(vaccines_collection.aggregate([
        {"$lookup": {
            "from": "children",
            "localField": "child_id",
            "foreignField": "_id",
            "as": "child_info"
        }}
    ]))
    return render_template("vaccine_history.html", records=records)

@app.route("/delete_vaccine/<id>")
def delete_vaccine(id):
    if "user" not in session:
        return redirect(url_for("login"))
    vaccines_collection.delete_one({"_id": ObjectId(id)})
    return redirect(url_for("vaccine_history"))

@app.route("/reminders")
def reminders():
    if "user" not in session:
        return redirect(url_for("login"))
    today = datetime.today()
    day1 = (today + timedelta(days=1)).strftime("%Y-%m-%d")
    day2 = (today + timedelta(days=2)).strftime("%Y-%m-%d")
    records = list(vaccines_collection.aggregate([
        {"$match": {"next_due": {"$in": [day1, day2]}}},
        {"$lookup": {
            "from": "children",
            "localField": "child_id",
            "foreignField": "_id",
            "as": "child_info"
        }}
    ]))
    return render_template("reminders.html", records=records)

@app.route("/call_reminder/<vaccine_id>")
def call_reminder(vaccine_id):
    if "user" not in session:
        return redirect(url_for("login"))
    record = vaccines_collection.find_one({"_id": ObjectId(vaccine_id)})
    if record:
        child = children_collection.find_one({"_id": record["child_id"]})
        if child:
            message = f"Vanakkam! {child['parent_name']},Ungal kuzhandhai{child['child_name']} -ku irukkira next vaccine name {record['vaccine_name']}  {record['next_due']}."
            response = VoiceResponse()
            response.say(message, voice="alice", language="en-IN")
            twilio_client.calls.create(
                to=VERIFIED_NUMBER,
                from_=TWILIO_FROM,
                twiml=str(response)
            )
    return redirect(url_for("reminders"))

def make_all_calls():
    target_date = (datetime.today() + timedelta(days=2)).strftime("%Y-%m-%d")
    records = list(vaccines_collection.aggregate([
        {"$match": {"next_due": target_date}},
        {"$lookup": {
            "from": "children",
            "localField": "child_id",
            "foreignField": "_id",
            "as": "child_info"
        }}
    ]))
    for record in records:
        if record["child_info"]:
            child = record["child_info"][0]
            message = f"Hello {child['parent_name']}, this is a reminder that {child['child_name']} is due for {record['vaccine_name']} on {record['next_due']}."
            response = VoiceResponse()
            response.say(message, voice="alice", language="en-IN")
            twilio_client.calls.create(
                to=VERIFIED_NUMBER,
                from_=TWILIO_FROM,
                twiml=str(response)
            )

@app.route("/call_all_reminders", methods=["GET"])
def call_all_reminders():
    if "user" not in session:
        return redirect(url_for("login"))
    threading.Thread(target=make_all_calls).start()
    return jsonify({"status": "success", "message": "Calls are being processed"})

@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))

if __name__ == "__main__":
    app.run(debug=True)
