"""
Teacher API - Railway Deployment Ready
Developer: Forid
"""

import json
import sqlite3
import requests
from bs4 import BeautifulSoup
from datetime import datetime
import re
import os
from flask import Flask, request, jsonify

app = Flask(__name__)

# ==========================================
# DATABASE - Using /tmp for Railway
# ==========================================

# Railway uses ephemeral storage - use /tmp
DB_DIR = "/tmp/data"
os.makedirs(DB_DIR, exist_ok=True)
DB_NAME = os.path.join(DB_DIR, "schools.db")

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS institutes (
            eiin TEXT PRIMARY KEY,
            name_bn TEXT,
            name_en TEXT,
            district TEXT,
            total_employees INTEGER DEFAULT 0,
            last_updated TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            institute_eiin TEXT,
            full_name TEXT,
            full_name_bn TEXT,
            mobile_no TEXT,
            designation_name_bn TEXT,
            subject_name TEXT,
            email TEXT,
            date_of_birth TEXT,
            FOREIGN KEY (institute_eiin) REFERENCES institutes(eiin) ON DELETE CASCADE
        )
    ''')
    conn.commit()
    conn.close()
    print("✅ Database initialized")

init_db()

def get_db():
    return sqlite3.connect(DB_NAME)

def save_institute(eiin, name_bn, name_en, district, total):
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        INSERT OR REPLACE INTO institutes (eiin, name_bn, name_en, district, total_employees, last_updated)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ''', (eiin, name_bn, name_en, district, total))
    conn.commit()
    conn.close()

def save_employees(eiin, employees):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM employees WHERE institute_eiin = ?", (eiin,))
    for emp in employees:
        c.execute('''
            INSERT INTO employees (institute_eiin, full_name, full_name_bn, mobile_no, designation_name_bn, subject_name, email, date_of_birth)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            eiin,
            emp.get('name', ''),
            emp.get('name_bn', ''),
            emp.get('mobile', ''),
            emp.get('designation', ''),
            emp.get('subject', ''),
            emp.get('email', ''),
            emp.get('dob', '')
        ))
    conn.commit()
    conn.close()

def get_institute_data(eiin):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM institutes WHERE eiin = ?", (eiin,))
    institute = c.fetchone()
    if not institute:
        conn.close()
        return None
    c.execute("SELECT * FROM employees WHERE institute_eiin = ?", (eiin,))
    employees = c.fetchall()
    conn.close()
    return {'institute': institute, 'employees': employees}

# ==========================================
# SCRAPER
# ==========================================

def scrape_emis(eiin):
    urls = [
        f"https://www.emis.gov.bd/institute/details.php?eiin={eiin}",
        f"https://emis.gov.bd/school_info.php?eiin={eiin}",
    ]
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    
    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=20)
            if response.status_code != 200:
                continue
            soup = BeautifulSoup(response.text, 'html.parser')
            
            name_bn = ""
            for selector in ['h2.institute-name', '.institute-name', 'h2', '.school-name', 'h1']:
                element = soup.select_one(selector)
                if element:
                    name_bn = element.text.strip()
                    break
            
            teachers = []
            tables = soup.find_all('table')
            for table in tables:
                rows = table.find_all('tr')
                for row in rows[1:]:
                    cols = row.find_all('td')
                    if len(cols) >= 3:
                        teachers.append({
                            'name': cols[0].text.strip() if len(cols) > 0 else '',
                            'designation': cols[1].text.strip() if len(cols) > 1 else '',
                            'subject': cols[2].text.strip() if len(cols) > 2 else '',
                            'mobile': cols[3].text.strip() if len(cols) > 3 else '',
                            'email': cols[4].text.strip() if len(cols) > 4 else '',
                            'dob': cols[5].text.strip() if len(cols) > 5 else ''
                        })
            
            return {
                'eiin': eiin,
                'name_bn': name_bn or f"Institute {eiin}",
                'name_en': '',
                'district': '',
                'teachers': teachers
            }
        except Exception as e:
            print(f"Error scraping {eiin}: {e}")
            continue
    return None

# ==========================================
# API ENDPOINTS
# ==========================================

@app.route('/')
def root():
    return jsonify({
        "name": "Teacher API",
        "developer": "Forid",
        "credit": "Developed by Forid - Full Stack Developer",
        "version": "1.0.0",
        "status": "Running on Railway 24/7",
        "endpoints": {
            "/teacher.php?eiin=121565": "Get teacher data",
            "/health": "Health check"
        }
    })

@app.route('/teacher.php')
def get_teacher_data():
    eiin = request.args.get('eiin', '')
    
    if not eiin or not re.match(r'^\d{6}$', eiin):
        return jsonify({"status": "error", "message": "Invalid EIIN. Must be 6 digits"}), 400
    
    data = get_institute_data(eiin)
    
    if not data:
        print(f"🔄 Scraping new data for {eiin}")
        scraped = scrape_emis(eiin)
        if scraped:
            save_institute(eiin, scraped['name_bn'], scraped['name_en'], scraped['district'], len(scraped['teachers']))
            save_employees(eiin, scraped['teachers'])
            data = get_institute_data(eiin)
    
    if not data:
        return jsonify({"status": "error", "message": "Institute not found"}), 404
    
    institute = data['institute']
    employees = data['employees']
    
    summary = {}
    for emp in employees:
        if emp[6]:
            summary[emp[6]] = summary.get(emp[6], 0) + 1
    
    response = {
        "status": "success",
        "lmnxdata": {
            "institute": {
                "eiin": institute[0],
                "name_bn": institute[1] or "",
                "name_en": institute[2] or "",
                "district": institute[3] or "",
                "total_employees": len(employees),
                "designation_summary": summary
            },
            "employees": [{
                "Id": emp[0],
                "EmpId": f"EMP{emp[0]}",
                "FullName": emp[2] or "",
                "FullNameBn": emp[3] or "NO DATA",
                "MobileNo": emp[4] or "",
                "DesignationNameBn": emp[6] or "",
                "SubjectName": emp[7] or "প্রযোজ্য নয়",
                "Email": emp[8] or "Not@vailable.com",
                "DateofBirth": emp[9] or "01-Jan-1970"
            } for emp in employees]
        },
        "developer": "Forid",
        "credit": "Developed by Forid - Full Stack Developer",
        "source": "Direct from EMIS.gov.bd",
        "timestamp": datetime.now().isoformat()
    }
    
    return jsonify(response)

@app.route('/health')
def health():
    return jsonify({
        "status": "alive",
        "developer": "Forid",
        "timestamp": datetime.now().isoformat()
    })

# ==========================================
# FOR RAILWAY - Use Gunicorn
# ==========================================

# This is the app that Gunicorn will use
# The app variable must exist at module level

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)