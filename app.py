import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
import hashlib

# --- KONFIGURACJA I BAZA DANYCH ---
DB_FILE = 'czas_pracy.db'

def init_db():
    """Inicjalizacja bazy danych SQLite"""
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    # Tabela pracowników
    c.execute('''CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password TEXT,
                    role TEXT,
                    full_name TEXT,
                    hourly_rate REAL
                )''')
    
    # Tabela czasu pracy
    c.execute('''CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT,
                    date TEXT,
                    start_time TEXT,
                    end_time TEXT,
                    break_minutes INTEGER,
                    activity_type TEXT,
                    project_desc TEXT,
                    total_hours REAL,
                    FOREIGN KEY(username) REFERENCES users(username)
                )''')
    
    # Utworzenie konta Admina (jeśli nie istnieje)
    # Domyślne hasło: admin123 (należy zmienić w produkcji)
    c.execute("SELECT * FROM users WHERE username = 'ibouw.info@gmail.com'")
    if not c.fetchone():
        hashed_pw = hashlib.sha256('admin123'.encode()).hexdigest()
        c.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?)", 
                  ('ibouw.info@gmail.com', hashed_pw, 'admin', 'Główny Administrator', 0))
    
    conn.commit()
    conn.close()

def run_query(query, params=(), fetch=False):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(query, params)
    if fetch:
        data = c.fetchall()
        conn.close()
        return data
    conn.commit()
    conn.close()

# --- LOGIKA BIZNESOWA HOLENDERSKIE PRAWO PRACY (ATW) ---
def check_dutch_law_compliance(df_logs):
    """Sprawdza naruszenia Arbeidstijdenwet (ATW)"""
    alerts = []
    
    if df_logs.empty:
        return alerts

    # Konwersja daty
    df_logs['date_obj'] = pd.to_datetime(df_logs['date'])
    
    # 1. Zasada 12 godzin (max 12h pracy na zmianę wliczając nadgodziny)
    overworked_days = df_logs[df_logs['total_hours'] > 12]
    for _, row in overworked_days.iterrows():
        alerts.append(f"⚠️ NARUSZENIE (Dzień): {row['full_name']} pracował {row['total_hours']:.2f}h w dniu {row['date']} (Max 12h).")

    # 2. Zasada 60 godzin (max 60h w tygodniu)
    df_logs['week'] = df_logs['date_obj'].dt.isocalendar().week
    weekly_hours = df_logs.groupby(['username', 'week'])['total_hours'].sum().reset_index()
    
    overworked_weeks = weekly_hours[weekly_hours['total_hours'] > 60]
    for _, row in overworked_weeks.iterrows():
        alerts.append(f"🔴 NARUSZENIE (Tydzień): Pracownik {row['username']} przekroczył 60h w tygodniu {row['week']} (Suma: {row['total_hours']:.2f}h).")

    return alerts

# --- INTERFEJS UŻYTKOWNIKA ---

def login_page():
    st.header("Logowanie do Systemu RCP")
    username = st.text_input("Email/Login")
    password = st.text_input("Hasło", type='password')
    
    if st.button("Zaloguj"):
        hashed_input = hashlib.sha256(password.encode()).hexdigest()
        user = run_query("SELECT * FROM users WHERE username = ? AND password = ?", (username, hashed_input), fetch=True)
        
        if user:
            st.session_state['logged_in'] = True
            st.session_state['username'] = username
            st.session_state['role'] = user[0][2]
            st.session_state['full_name'] = user[0][3]
            st.rerun()
        else:
            st.error("Błędny login lub hasło")

def admin_panel():
    st.title(f"Panel Pracodawcy: {st.session_state['full_name']}")
    
    tab1, tab2, tab3 = st.tabs(["📊 Raporty i Czas Pracy", "👥 Zarządzanie Pracownikami", "⚠️ Kontrola Prawa Pracy"])

    with tab1:
        st.subheader("Podgląd czasu pracy wszystkich pracowników")
        
        # Pobranie danych
        conn = sqlite3.connect(DB_FILE)
        query = """
        SELECT u.full_name, l.date, l.activity_type, l.project_desc, l.total_hours, l.start_time, l.end_time 
        FROM logs l JOIN users u ON l.username = u.username
        ORDER BY l.date DESC
        """
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        # Filtrowanie po miesiącu
        current_month = datetime.now().strftime("%Y-%m")
        selected_month = st.selectbox("Wybierz miesiąc (RRRR-MM)", df['date'].str[:7].unique(), index=0 if not df.empty else None)
        
        if selected_month and not df.empty:
            df_filtered = df[df['date'].str.startswith(selected_month)]
            st.dataframe(df_filtered)
            
            # Podsumowanie
            st.markdown("### Podsumowanie miesiąca")
            summary = df_filtered.groupby(['full_name', 'activity_type'])['total_hours'].sum().unstack().fillna(0)
            st.write(summary)
            
            st.download_button("Pobierz raport (CSV)", df_filtered.to_csv().encode('utf-8'), "raport.csv")

    with tab2:
        st.subheader("Dodaj / Usuń Pracownika")
        
        with st.form("add_user"):
            new_email = st.text_input("Email pracownika")
            new_pass = st.text_input("Hasło tymczasowe")
            new_name = st.text_input("Pełne imię i nazwisko")
            new_rate = st.number_input("Stawka godzinowa (€)", min_value=0.0)
            submitted = st.form_submit_button("Dodaj pracownika")
            
            if submitted and new_email and new_pass:
                try:
                    hashed = hashlib.sha256(new_pass.encode()).hexdigest()
                    run_query("INSERT INTO users VALUES (?, ?, 'user', ?, ?)", (new_email, hashed, new_name, new_rate))
                    st.success(f"Dodano pracownika: {new_name}")
                except sqlite3.IntegrityError:
                    st.error("Taki użytkownik już istnieje!")

        st.markdown("---")
        st.subheader("Lista pracowników")
        users = run_query("SELECT username, full_name, role FROM users", fetch=True)
        for u in users:
            col1, col2, col3 = st.columns([2,2,1])
            col1.write(f"**{u[1]}** ({u[0]})")
            col2.write(f"Rola: {u[2]}")
            if u[2] != 'admin':
                if col3.button("Usuń", key=u[0]):
                    run_query("DELETE FROM users WHERE username = ?", (u[0],))
                    st.warning(f"Usunięto {u[1]}")
                    st.rerun()

    with tab3:
        st.subheader("Nadzór Prawa Pracy (Arbeidstijdenwet)")
        # Analiza pod kątem przekroczeń
        conn = sqlite3.connect(DB_FILE)
        df_all = pd.read_sql_query("SELECT l.*, u.full_name FROM logs l JOIN users u ON l.username = u.username", conn)
        conn.close()
        
        alerts = check_dutch_law_compliance(df_all)
        
        if alerts:
            for alert in alerts:
                st.error(alert)
        else:
            st.success("Brak wykrytych naruszeń prawa pracy w zarejestrowanych godzinach.")

def employee_panel():
    st.title(f"Panel Pracownika: {st.session_state['full_name']}")
    
    st.info("Wypełnij poniższy formularz, aby zarejestrować godziny.")
    
    with st.form("log_time"):
        col1, col2 = st.columns(2)
        date = col1.date_input("Data", datetime.now())
        activity = col2.selectbox("Rodzaj aktywności", ["Praca", "Urlop", "Choroba", "Nadgodziny"])
        
        col3, col4 = st.columns(2)
        start = col3.time_input("Godzina rozpoczęcia", datetime.now().time())
        end = col4.time_input("Godzina zakończenia", (datetime.now() + timedelta(hours=8)).time())
        
        break_time = st.number_input("Przerwa (minuty)", min_value=0, value=30, step=15)
        project = st.text_input("Opis miejsca pracy / Projekt")
        
        submitted = st.form_submit_button("Zapisz godziny")
        
        if submitted:
            # Obliczenia czasu
            t1 = timedelta(hours=start.hour, minutes=start.minute)
            t2 = timedelta(hours=end.hour, minutes=end.minute)
            duration = t2 - t1
            total_hours = duration.total_seconds() / 3600 - (break_time / 60)
            
            if total_hours < 0:
                st.error("Godzina zakończenia musi być późniejsza niż rozpoczęcia!")
            else:
                run_query("""INSERT INTO logs (username, date, start_time, end_time, break_minutes, activity_type, project_desc, total_hours)
                             VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                          (st.session_state['username'], date, str(start), str(end), break_time, activity, project, total_hours))
                st.success(f"Zapisano! Przepracowano: {total_hours:.2f}h")

    st.markdown("---")
    st.subheader("Twoja historia w tym miesiącu")
    
    conn = sqlite3.connect(DB_FILE)
    my_logs = pd.read_sql_query("SELECT date, activity_type, project_desc, total_hours FROM logs WHERE username = ? ORDER BY date DESC", 
                                conn, params=(st.session_state['username'],))
    conn.close()
    
    st.dataframe(my_logs)
    
    total_h = my_logs['total_hours'].sum()
    st.metric("Suma godzin (wszystkie)", f"{total_h:.2f} h")

# --- GŁÓWNA PĘTLA APLIKACJI ---
if __name__ == "__main__":
    st.set_page_config(page_title="NL WorkTime Manager", layout="wide")
    init_db()
    
    if 'logged_in' not in st.session_state:
        st.session_state['logged_in'] = False

    if not st.session_state['logged_in']:
        login_page()
    else:
        sidebar = st.sidebar
        sidebar.write(f"Zalogowany: **{st.session_state['full_name']}**")
        if sidebar.button("Wyloguj"):
            st.session_state['logged_in'] = False
            st.rerun()
            
        if st.session_state['role'] == 'admin':
            admin_panel()
        else:
            employee_panel()
