from flask import Flask, request, jsonify, send_file
import pdfplumber, re, tempfile, os
from datetime import datetime
from ics import Calendar, Event
from flask_cors import CORS

app = Flask(__name__)
CORS(app, supports_credentials=True, origins=["http://127.0.0.1:5500", "http://localhost:5500"])

# Store last generated ICS file path globally
last_ics_path = None

# Regex patterns
date_pattern = r'\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|' \
               r'\d{4}[/-]\d{1,2}[/-]\d{1,2}|' \
               r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s?\d{1,2},?\s?\d{0,4})\b'

time_pattern = r'\b(?:\d{1,2}:\d{2}\s?(?:AM|PM|am|pm)?|' \
               r'\d{1,2}\s?(?:AM|PM|am|pm))\b'

event_keywords = r'(Assignment\s?\d+|A\d+\s?(?:Part\s?[A-C])?|Midterm|Exam|Final|Project|Class\s?Time|Tutorial)'

def normalize_date(date_str):
    formats = [
        "%m/%d/%Y", "%m/%d/%y",
        "%Y-%m-%d",
        "%b %d %Y", "%b %d, %Y",
        "%B %d %Y", "%B %d, %Y",
        "%b %d", "%B %d"
    ]
    current_year = datetime.now().year
    clean = date_str.replace(",", "").strip()

    for fmt in formats:
        try:
            dt = datetime.strptime(clean, fmt)
            if "%Y" not in fmt:
                dt = dt.replace(year=current_year)
            return dt.strftime("%Y-%m-%d")
        except:
            continue
    return None

def export_to_ics(events):
    """Convert parsed events into an .ics calendar file"""
    c = Calendar()

    for e in events:
        if not e.get("date"):
            continue

        date_str = e["date"]
        time_str = e.get("time")
        dt = None

        if time_str:
            try:
                dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %I:%M %p")
            except:
                try:
                    dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
                except:
                    pass
        if dt is None:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
            except:
                continue

        cal_event = Event()
        cal_event.name = e.get("event", "Course Event")
        cal_event.begin = dt
        cal_event.description = e.get("context", "")
        c.events.add(cal_event)

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".ics")
    with open(tmp.name, "w", encoding="utf-8") as f:
        f.write(c.serialize())   # proper ICS serialization
    return tmp.name

@app.route("/upload", methods=["POST", "OPTIONS"])
def upload_pdf():
    global last_ics_path
    if request.method == "OPTIONS":
        return jsonify({"status": "ok"}), 200

    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
        

    file = request.files["file"]
    results, seen = [], set()

    try:
        with pdfplumber.open(file) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if not text: continue
                for line in text.splitlines():
                    dates = re.findall(date_pattern, line)
                    events = re.findall(event_keywords, line, re.IGNORECASE)
                    times = re.findall(time_pattern, line)
                    for d in dates:
                        clean_date = normalize_date(d)
                        if not clean_date:
                            continue
                        event_name = events[0] if events else "General Deadline"
                        key = (event_name, clean_date)
                        if key not in seen:
                            seen.add(key)
                            results.append({
                                "event": event_name,
                                "date": clean_date,
                                "time": times[0] if times else None,
                                "context": line.strip()
                            })
    except Exception as e:
        return jsonify({"error": f"Failed to process PDF: {str(e)}"}), 500

    if not results:
        return jsonify({"error": "No events found"}), 200

    # save ICS globally
    last_ics_path = export_to_ics(results)
    return jsonify({"events": results, "ics_file": "/download"})

@app.route("/download", methods=["GET"])
def download_ics():
    global last_ics_path
    if not last_ics_path or not os.path.exists(last_ics_path):
        return jsonify({"error": "No ICS generated yet"}), 400
    return send_file(last_ics_path, as_attachment=True, download_name="syllabus_events.ics")

if __name__ == "__main__":
    app.run(debug=True, port=5000)
