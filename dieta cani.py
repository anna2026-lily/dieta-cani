import json
import streamlit as st
import pandas as pd
import gspread
from datetime import datetime
from zoneinfo import ZoneInfo

st.set_page_config(page_title="Tosca & Evita", page_icon="🐕", layout="centered")

CANI = ["Tosca", "Evita"]
PASTI = ["1° pasto", "2° pasto"]
# valori per 100 g: kcal, grammi (proteine...fibre), milligrammi (minerali)
NUTRIENTI = ["kcal", "proteine", "carboidrati", "grassi", "fibre",
             "calcio", "fosforo", "sodio", "potassio", "magnesio", "ferro", "zinco"]
COL_ALIMENTI = ["nome"] + NUTRIENTI + ["nota"]
COL_PASTI = ["data", "ora", "cane", "pasto", "alimento", "grammi"]
COL_PROFILI = ["cane", "peso_kg"] + NUTRIENTI
UNITA = {"kcal": "kcal", "proteine": "g", "carboidrati": "g", "grassi": "g", "fibre": "g"}


def adesso():
    return datetime.now(ZoneInfo("Europe/Rome"))


@st.cache_resource
def foglio():
    gc = gspread.service_account_from_dict(json.loads(st.secrets["gcp_json"]))
    return gc.open_by_key(st.secrets["sheet_id"])


def scheda(nome, colonne):
    sh = foglio()
    try:
        return sh.worksheet(nome)
    except gspread.WorksheetNotFound:
        w = sh.add_worksheet(nome, rows=1000, cols=len(colonne))
        w.append_row(colonne)
        return w


@st.cache_data(ttl=20)
def leggi(nome, colonne):
    df = pd.DataFrame(scheda(nome, colonne).get_all_records(), columns=colonne)
    for c in colonne:
        if c in NUTRIENTI or c in ("grammi", "peso_kg"):
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    return df


alimenti = leggi("alimenti", COL_ALIMENTI)
pasti = leggi("pasti", COL_PASTI)
profili = leggi("profili", COL_PROFILI)

st.title("🐕 Tosca & Evita")
tab_pasto, tab_oggi, tab_alimenti, tab_profili, tab_storico = st.tabs(
    ["Pasto", "Oggi", "Alimenti", "Profili", "Storico"])

# ---------- PASTO ----------
with tab_pasto:
    cane = st.radio("Cane", CANI, horizontal=True)
    c1, c2 = st.columns(2)
    pasto = c1.selectbox("Pasto", PASTI)
    giorno = c2.date_input("Data", adesso().date())

    if "carrello" not in st.session_state:
        st.session_state.carrello = []

    if alimenti.empty:
        st.info("Prima aggiungi qualche alimento nella scheda Alimenti.")
    else:
        alim = st.selectbox("Alimento", alimenti["nome"].tolist())
        grammi = st.number_input("Grammi", min_value=0.0, step=5.0)
        if st.button("➕ Aggiungi al pasto") and grammi > 0:
            st.session_state.carrello.append({"alimento": alim, "grammi": grammi})
            st.rerun()

    if st.session_state.carrello:
        st.dataframe(pd.DataFrame(st.session_state.carrello),
                     hide_index=True, use_container_width=True)
        s1, s2 = st.columns(2)
        if s1.button("✅ Salva pasto", type="primary"):
            ora = adesso().strftime("%H:%M")
            righe = [[str(giorno), ora, cane, pasto, r["alimento"], r["grammi"]]
                     for r in st.session_state.carrello]
            scheda("pasti", COL_PASTI).append_rows(righe)
            st.session_state.carrello = []
            st.cache_data.clear()
            st.success(f"Pasto salvato per {cane}")
            st.rerun()
        if s2.button("🗑️ Svuota"):
            st.session_state.carrello = []
            st.rerun()

# ---------- OGGI ----------
with tab_oggi:
    g = st.date_input("Giorno", adesso().date(), key="giorno_oggi")
    m = pasti.merge(alimenti, left_on="alimento", right_on="nome", how="left")
    for n in NUTRIENTI:
        m[n] = m[n].fillna(0) * m["grammi"] / 100
    for c in CANI:
        st.subheader(c)
        d = m[(m["data"].astype(str) == str(g)) & (m["cane"] == c)]
        if d.empty:
            st.caption("Nessun pasto registrato.")
            continue
        for p, dd in d.groupby("pasto"):
            st.markdown(f"**{p}**")
            st.dataframe(dd[["ora", "alimento", "grammi"]],
                         hide_index=True, use_container_width=True)
        tot = d[NUTRIENTI].sum()
        p = profili[profili["cane"] == c]
        if p.empty:
            st.dataframe(tot.round(1).rename("assunto").to_frame(),
                         use_container_width=True)
        else:
            obj = p.iloc[0][NUTRIENTI].astype(float)
            perc = (tot / obj.where(obj > 0) * 100).round(0)
            st.dataframe(pd.DataFrame({"assunto": tot.round(1),
                                       "obiettivo": obj,
                                       "%": perc}),
                         use_container_width=True)
        if tot["fosforo"] > 0:
            st.caption(f"Rapporto calcio/fosforo: {tot['calcio'] / tot['fosforo']:.2f}")

# ---------- ALIMENTI ----------
with tab_alimenti:
    st.caption("Valori per 100 g: kcal, proteine/carboidrati/grassi/fibre in g, "
               "minerali in mg. Puoi modificare, aggiungere o togliere righe.")
    ed = st.data_editor(alimenti, num_rows="dynamic", use_container_width=True,
                        hide_index=True, key="editor_alimenti")
    if st.button("💾 Salva alimenti", type="primary"):
        ed = ed[ed["nome"].astype(str).str.strip() != ""].fillna("")
        w = scheda("alimenti", COL_ALIMENTI)
        w.clear()
        w.update(range_name="A1", values=[COL_ALIMENTI] + ed[COL_ALIMENTI].values.tolist())
        st.cache_data.clear()
        st.success("Alimenti salvati")
        st.rerun()

# ---------- PROFILI ----------
with tab_profili:
    st.caption("Fabbisogno giornaliero di ogni cane. Imposta tu i valori "
               "(meglio concordarli con il veterinario).")
    nuovi = []
    for c in CANI:
        r = profili[profili["cane"] == c]
        r = r.iloc[0] if not r.empty else None
        with st.expander(c, expanded=(c == CANI[0])):
            peso = st.number_input("Peso (kg)", min_value=0.0, step=0.1,
                                   value=float(r["peso_kg"]) if r is not None else 0.0,
                                   key=f"peso_{c}")
            vals = {}
            cols = st.columns(2)
            for i, n in enumerate(NUTRIENTI):
                vals[n] = cols[i % 2].number_input(
                    f"{n} ({UNITA.get(n, 'mg')})", min_value=0.0, step=1.0,
                    value=float(r[n]) if r is not None else 0.0, key=f"{n}_{c}")
        nuovi.append([c, peso] + [vals[n] for n in NUTRIENTI])
    if st.button("💾 Salva profili", type="primary"):
        w = scheda("profili", COL_PROFILI)
        w.clear()
        w.update(range_name="A1", values=[COL_PROFILI] + nuovi)
        st.cache_data.clear()
        st.success("Profili salvati")
        st.rerun()

# ---------- STORICO ----------
with tab_storico:
    st.caption("Qui puoi correggere i pasti (tocca una cella) o eliminarli "
               "(spunta 'elimina'). Le modifiche si applicano solo dopo la conferma.")
    f = st.radio("Cane", ["Tutti"] + CANI, horizontal=True, key="filtro_storico")
    gs = st.date_input("Giorno", adesso().date(), key="giorno_storico")
    mask = pasti["data"].astype(str) == str(gs)
    if f != "Tutti":
        mask &= pasti["cane"] == f
    sub = pasti[mask].copy()
    sub.insert(0, "elimina", False)
    if sub.empty:
        st.caption("Nessun pasto in questo giorno.")
    else:
        ed = st.data_editor(
            sub, hide_index=True, use_container_width=True,
            key=f"ed_storico_{f}_{gs}",
            column_config={
                "cane": st.column_config.SelectboxColumn("cane", options=CANI),
                "pasto": st.column_config.SelectboxColumn("pasto", options=PASTI),
                "alimento": st.column_config.SelectboxColumn(
                    "alimento", options=alimenti["nome"].tolist()),
                "grammi": st.column_config.NumberColumn("grammi", min_value=0.0, step=5.0),
            })
        conferma = st.checkbox("Confermo le modifiche e le eliminazioni")
        if st.button("💾 Salva modifiche", disabled=not conferma):
            nuovo = pasti.copy()
            nuovo.loc[ed.index, COL_PASTI] = ed[COL_PASTI]
            nuovo = nuovo.drop(index=ed.index[ed["elimina"]])
            w = scheda("pasti", COL_PASTI)
            w.clear()
            w.update(range_name="A1",
                     values=[COL_PASTI] + nuovo[COL_PASTI].values.tolist())
            st.cache_data.clear()
            st.success("Pasti aggiornati")
            st.rerun()
