# 🔥 IMPORTS
from flask import Flask, request, jsonify
from flask_cors import CORS
import firebase_admin
from firebase_admin import credentials, firestore
from collections import defaultdict
import time

# 🔥 FIREBASE INIT
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# 🔥 LOAD DATASET
def load_dataset():
    docs = db.collection("draw_results").stream()
    dataset = []

    for doc in docs:
        data = doc.to_dict()
        numbers = data.get("numbers", [])

        for idx, num in enumerate(numbers):
            try:
                num = int(num)
            except:
                continue

            if idx == 0:
                position = 1
            elif idx <= 3:
                position = 2
            else:
                position = 3

            dataset.append({
                "number": num,
                "position": position
            })

    return dataset

# 🔥 INITIAL AI BUILD
DATASET = load_dataset()

number_stats = defaultdict(list)

for i, item in enumerate(DATASET):
    number_stats[item["number"]].append({
        "index": i,
        "position": item["position"]
    })

TOTAL_ENTRIES = len(DATASET)

# 🔥 PROBABILITY FUNCTION
def calculate_probability(bond_number):

    occurrences = number_stats.get(bond_number, [])
    win_count = len(occurrences)

    freq_score = 1 / (win_count + 1) if win_count else 1

    if win_count:
        last_index = occurrences[-1]["index"]
        recency_score = (TOTAL_ENTRIES - last_index) / TOTAL_ENTRIES
    else:
        recency_score = 1

    position_score = 0
    for o in occurrences:
        if o["position"] == 1:
            position_score += 1
        elif o["position"] == 2:
            position_score += 0.6
        else:
            position_score += 0.2

    position_score = position_score / win_count if win_count else 0.5

    final = (0.4*freq_score)+(0.4*recency_score)+(0.2*position_score)

    return round(final*100,2)

# 🔥 RETRAIN MODEL
def retrain_model():
    global DATASET, number_stats, TOTAL_ENTRIES

    DATASET = load_dataset()
    number_stats = defaultdict(list)

    for i, item in enumerate(DATASET):
        number_stats[item["number"]].append({
            "index": i,
            "position": item["position"]
        })

    TOTAL_ENTRIES = len(DATASET)

    return {"status": "retrained"}

# 🔥 ADD BOND + CHECK
def add_bond_and_check(user_id, bond_id, denomination="Rs.750"):

    bond_number = int(bond_id.replace("B-", ""))
    prob = calculate_probability(bond_number)

    # Save bond
    db.collection("artifacts")\
      .document("default-app-id")\
      .collection("users")\
      .document(user_id)\
      .collection("bonds")\
      .document(bond_id)\
      .set({
          "number": bond_id,
          "denomination": denomination,
          "probability": prob,
          "trackedSince": firestore.SERVER_TIMESTAMP
      })

    return {
        "bond": bond_id,
        "probability": prob
    }

# 🔥 UPDATE ALL USERS
def update_all_users_bonds():

    users = db.collection("artifacts")\
        .document("default-app-id")\
        .collection("users")\
        .stream()

    for user in users:
        user_id = user.id

        bonds = db.collection("artifacts")\
            .document("default-app-id")\
            .collection("users")\
            .document(user_id)\
            .collection("bonds")\
            .stream()

        for bond in bonds:
            bond_id = bond.id
            bond_number = int(bond_id.replace("B-", ""))

            prob = calculate_probability(bond_number)

            bond.reference.update({
                "probability": prob
            })

    return {"status": "updated"}

# 🔥 WINNER CHECK
def check_winners_and_notify():

    docs = db.collection("draw_results").stream()

    latest_doc = None
    latest_date = ""

    for doc in docs:
        data = doc.to_dict()
        date = data.get("date", "")

        if date > latest_date:
            latest_date = date
            latest_doc = data

    if not latest_doc:
        return {"status": "no draw"}

    numbers = latest_doc.get("numbers", [])

    users = db.collection("artifacts")\
        .document("default-app-id")\
        .collection("users")\
        .stream()

    for user in users:
        user_id = user.id

        bonds = db.collection("artifacts")\
            .document("default-app-id")\
            .collection("users")\
            .document(user_id)\
            .collection("bonds")\
            .stream()

        for bond in bonds:
            bond_id = bond.id
            bond_number = int(bond_id.replace("B-", ""))

            for idx, num in enumerate(numbers):
                try:
                    num = int(num)
                except:
                    continue

                if bond_number == num:

                    position = 1 if idx == 0 else 2 if idx <= 3 else 3

                    db.collection("artifacts")\
                      .document("default-app-id")\
                      .collection("users")\
                      .document(user_id)\
                      .collection("notifications")\
                      .add({
                          "title": "🎉 Congratulations!",
                          "message": f"Bond {bond_id} won position {position}",
                          "createdAt": int(time.time())
                      })

                    break

    return {"status": "winner check done"}

# 🔥 FLASK API
app = Flask(__name__)
CORS(app)

@app.route('/')
def home():
    return "API Running"

# USER APIs
@app.route('/getProbability', methods=['POST'])
def get_prob():
    data = request.json
    bond_id = data.get("bondId")

    bond_number = int(bond_id.replace("B-", ""))
    prob = calculate_probability(bond_number)

    return jsonify({"probability": prob})

@app.route('/addBond', methods=['POST'])
def add_bond():
    data = request.json
    return jsonify(add_bond_and_check(
        data.get("userId"),
        data.get("bondId"),
        data.get("denomination", "Rs.750")
    ))

# ADMIN APIs
@app.route('/admin/retrain')
def retrain():
    return jsonify(retrain_model())

@app.route('/admin/updateAll')
def update_all():
    return jsonify(update_all_users_bonds())

@app.route('/admin/checkWinners')
def check_winners():
    return jsonify(check_winners_and_notify())

@app.route('/admin/fullUpdate')
def full_update():
    retrain_model()
    update_all_users_bonds()
    check_winners_and_notify()

    return jsonify({"status": "all done"})

# 🔥 RUN SERVER
if __name__ == '__main__':
    app.run()