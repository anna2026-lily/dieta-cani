import json
import streamlit as st
import pandas as pd
import gspread
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

st.set_page_config(page_title="Tosca & Evita", page_icon="🐕", layout="wide")

CANI = ["Tosca", "Evita"]
PASTI = ["1° pasto", "2° pasto", "3° pasto"]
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
    righe = scheda(nome, colonne).get_all_records(numericise_ignore=["all"])
    df = pd.DataFrame(righe, columns=colonne)
    for c in colonne:
        if c in NUTRIENTI or c in ("grammi", "peso_kg"):
            df[c] = pd.to_numeric(
                df[c].astype(str).str.strip().str.replace(",", ".", regex=False),
                errors="coerce").fillna(0.0)
    return df


alimenti = leggi("alimenti", COL_ALIMENTI)
alimenti = alimenti.sort_values(
    "nome", key=lambda s: s.astype(str).str.lower()).reset_index(drop=True)
pasti = leggi("pasti", COL_PASTI)
profili = leggi("profili", COL_PROFILI)


def pasti_con_nutrienti():
    m = pasti.merge(alimenti, left_on="alimento", right_on="nome", how="left")
    for n in NUTRIENTI:
        m[n] = m[n].fillna(0) * m["grammi"] / 100
    return m


def fmt(v):
    return f"{v:g}".replace(".", ",")


def campo(label, valore=None, key=None, contenitore=st):
    """Campo numerico: accetta virgola o punto, parte vuoto se valore è None."""
    testo = contenitore.text_input(label, value="" if valore is None else fmt(valore),
                                   placeholder="0", key=key)
    t = testo.strip().replace(",", ".")
    if not t:
        return 0.0
    try:
        return max(float(t), 0.0)
    except ValueError:
        contenitore.warning("Numero non valido")
        return 0.0


TOLLERANZA = 10  # % di scarto accettato attorno all'obiettivo (verde)
ALTEZZA_TAB = 35 * (len(NUTRIENTI) + 1) + 16  # tutte le righe visibili, senza scorrere
LEGENDA = (f"🟩 nei limiti (±{TOLLERANZA}% dell'obiettivo) · "
           "🟥 manca · 🟧 oltre il limite")


def tabella_obiettivi(tot, obj):
    df = pd.DataFrame({
        "assunto": tot,
        "obiettivo": obj,
        "manca": (obj - tot).clip(lower=0),
        "oltre": (tot - obj).clip(lower=0),
        "%": (tot / obj.where(obj > 0) * 100).round(0)})

    def colore(riga):
        p = riga["%"]
        if pd.isna(p):
            return [""] * len(riga)
        if p < 100 - TOLLERANZA:
            bg = "#c62828"
        elif p > 100 + TOLLERANZA:
            bg = "#ef6c00"
        else:
            bg = "#2e7d32"
        return [f"background-color: {bg}; color: white"] * len(riga)

    return df.style.apply(colore, axis=1).format(precision=1, na_rep="–")


def salva_pasti(df):
    w = scheda("pasti", COL_PASTI)
    w.clear()
    w.update(range_name="A1", values=[COL_PASTI] + df[COL_PASTI].values.tolist())
    st.cache_data.clear()


COLORI = {"Tosca": "blue", "Evita": "violet"}
cane = st.radio("Di quale cane vuoi occuparti?", CANI, horizontal=True, key="cane_attivo")
st.header(f"🐕 :{COLORI[cane]}[{cane}]")
if st.session_state.get("cane_prec") != cane:  # cambio cane: il pasto in preparazione riparte
    st.session_state.carrello = []
    st.session_state.cane_prec = cane

tab_pasto, tab_oggi, tab_riepilogo, tab_alimenti, tab_profili, tab_storico = st.tabs(
    ["Pasto", "Oggi", "Riepilogo", "Alimenti", "Profili", "Storico"])

# ---------- PASTO ----------
with tab_pasto:
    c1, c2 = st.columns(2)
    pasto = c1.selectbox("Pasto", PASTI)
    giorno = c2.date_input("Data", adesso().date())

    if "carrello" not in st.session_state:
        st.session_state.carrello = []

    if alimenti.empty:
        st.info("Prima aggiungi qualche alimento nella scheda Alimenti.")
    else:
        alim = st.selectbox("Alimento", alimenti["nome"].tolist())
        rp = st.session_state.setdefault("rn_pasto", 0)
        grammi = campo("Grammi", None, key=f"grammi_pasto_{rp}")
        if st.button("➕ Aggiungi al pasto") and grammi > 0:
            st.session_state.carrello.append({"alimento": alim, "grammi": grammi})
            st.session_state.rn_pasto += 1  # nuovo campo vuoto
            st.rerun()

    if st.session_state.carrello:
        principali = ["kcal", "proteine", "carboidrati", "grassi", "calcio",
                      "fosforo", "potassio", "sodio", "magnesio", "ferro", "zinco"]
        car = pd.DataFrame(st.session_state.carrello).merge(
            alimenti, left_on="alimento", right_on="nome", how="left")
        for n in principali:
            car[n] = car[n].fillna(0) * car["grammi"] / 100
        vista = car[["alimento", "grammi"] + principali].copy()
        totale = vista[["grammi"] + principali].sum()
        vista.loc[len(vista)] = ["TOTALE"] + totale.tolist()
        st.dataframe(vista.round(2), hide_index=True, use_container_width=True)
        st.caption("kcal · proteine/carboidrati/grassi in g · minerali in mg")

        p_cane = profili[profili["cane"] == cane]
        if not p_cane.empty:
            obj = p_cane.iloc[0][principali].astype(float)
            perc = (totale[principali] / obj.where(obj > 0) * 100).dropna().round(1)
            if not perc.empty:
                st.caption("Questo pasto copre, dell'obiettivo giornaliero di "
                           f"{cane}: " + " · ".join(f"{n} {v:g}%" for n, v in perc.items()))
        if totale["fosforo"] > 0:
            st.caption(f"Rapporto calcio/fosforo del pasto: "
                       f"{totale['calcio'] / totale['fosforo']:.2f}")
        s1, s2 = st.columns(2)
        if s1.button("✅ Salva pasto", type="primary"):
            ora = adesso().strftime("%H:%M")
            righe = [[str(giorno), ora, cane, pasto, r["alimento"], r["grammi"]]
                     for r in st.session_state.carrello]
            scheda("pasti", COL_PASTI).append_rows(righe)
            st.session_state.carrello = []
            st.cache_data.clear()
            st.toast(f"Pasto salvato per {cane}")
            st.rerun()
        if s2.button("🗑️ Svuota"):
            st.session_state.carrello = []
            st.rerun()

# ---------- OGGI ----------
with tab_oggi:
    g = st.date_input("Giorno", adesso().date(), key="giorno_oggi")
    st.caption(LEGENDA)
    m = pasti_con_nutrienti()
    for c in [cane]:
        st.subheader(c)
        d = m[(m["data"].astype(str) == str(g)) & (m["cane"] == c)]
        if d.empty:
            st.caption("Nessun pasto registrato.")
            continue
        for p, dd in d.groupby("pasto"):
            st.markdown(f"**{p}**")
            st.dataframe(dd[["ora", "alimento", "grammi"]],
                         hide_index=True, use_container_width=True)
            with st.expander(f"Cambia dosi · {p}"):
                st.caption("Dose totale di ogni alimento in questo pasto: "
                           "cambia il numero e salva.")
                tot_alim = dd.groupby("alimento")["grammi"].sum()
                nuove = {}
                for a, gr in tot_alim.items():
                    nuove[a] = campo(f"{a} (g)", float(gr),
                                     key=f"dose_{c}_{p}_{g}_{a}_{gr:g}")
                if st.button("💾 Salva dosi", key=f"sd_{c}_{p}_{g}"):
                    nuovo = pasti.copy()
                    cambiato = False
                    for a, nv in nuove.items():
                        vecchia = float(tot_alim[a])
                        if vecchia > 0 and abs(nv - vecchia) > 1e-9:
                            idxs = dd.index[dd["alimento"] == a]
                            nuovo.loc[idxs, "grammi"] = (
                                nuovo.loc[idxs, "grammi"] * nv / vecchia).round(1)
                            cambiato = True
                    if cambiato:
                        salva_pasti(nuovo)
                        st.success("Dosi aggiornate")
                        st.rerun()
                st.divider()
                fatt = campo("Oppure moltiplica tutto il pasto per (1,2 = +20%)", 1.0,
                             key=f"mol_{c}_{p}_{g}")
                if st.button("Applica", key=f"app_{c}_{p}_{g}") and 0.1 <= fatt <= 5:
                    nuovo = pasti.copy()
                    nuovo.loc[dd.index, "grammi"] = (
                        nuovo.loc[dd.index, "grammi"] * fatt).round(1)
                    salva_pasti(nuovo)
                    st.success("Dosi aggiornate")
                    st.rerun()
            with st.expander(f"Elimina o sposta righe · {p}"):
                rr = st.session_state.setdefault("rn_righe", 0)
                opzioni = {f"{k}. {riga['ora']} · {riga['alimento']} · {riga['grammi']:g} g": i
                           for k, (i, riga) in enumerate(dd.iterrows(), start=1)}
                scelte = st.multiselect("Seleziona le righe", list(opzioni),
                                        key=f"sel_{c}_{p}_{g}_{rr}")
                altro = st.selectbox("Sposta in", [x for x in PASTI if x != p],
                                     key=f"dest_{c}_{p}_{g}_{rr}")
                conf = st.checkbox("Confermo l'operazione", key=f"cf_{c}_{p}_{g}_{rr}")
                b1, b2 = st.columns(2)
                pronto = bool(scelte) and conf
                idxs = [opzioni[s] for s in scelte]
                if b1.button("🗑️ Elimina righe", disabled=not pronto,
                             key=f"del_{c}_{p}_{g}_{rr}"):
                    salva_pasti(pasti.drop(index=idxs))
                    st.session_state.rn_righe += 1
                    st.toast("Righe eliminate")
                    st.rerun()
                if b2.button(f"↪️ Sposta nel {altro}", disabled=not pronto,
                             key=f"mv_{c}_{p}_{g}_{rr}"):
                    nuovo = pasti.copy()
                    nuovo.loc[idxs, "pasto"] = altro
                    salva_pasti(nuovo)
                    st.session_state.rn_righe += 1
                    st.toast(f"Righe spostate nel {altro}")
                    st.rerun()
        tot = d[NUTRIENTI].sum()
        p = profili[profili["cane"] == c]
        if p.empty:
            st.dataframe(tot.round(1).rename("assunto").to_frame(),
                         use_container_width=True)
        else:
            obj = p.iloc[0][NUTRIENTI].astype(float)
            st.dataframe(tabella_obiettivi(tot, obj),
                         use_container_width=True, height=ALTEZZA_TAB)
        if tot["fosforo"] > 0:
            st.caption(f"Rapporto calcio/fosforo: {tot['calcio'] / tot['fosforo']:.2f}")

# ---------- RIEPILOGO ----------
with tab_riepilogo:
    st.caption("Quanto manca per raggiungere l'obiettivo del periodo "
               "(obiettivo giornaliero × giorni del periodo).")
    periodo = st.radio("Periodo", ["Giorno", "Settimana", "Mese"], horizontal=True)
    gr = st.date_input("Giorno di riferimento", adesso().date(), key="giorno_riepilogo")
    if periodo == "Giorno":
        inizio = fine = gr
    elif periodo == "Settimana":
        inizio = gr - timedelta(days=gr.weekday())
        fine = inizio + timedelta(days=6)
    else:
        inizio = gr.replace(day=1)
        fine = (inizio.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    giorni = (fine - inizio).days + 1
    st.caption(f"Dal {inizio:%d/%m/%Y} al {fine:%d/%m/%Y} ({giorni} giorni)")
    st.caption(LEGENDA)

    m2 = pasti_con_nutrienti()
    dt = pd.to_datetime(m2["data"], errors="coerce")
    for c, col in [(cane, st)]:
        col.subheader(c)
        sel = m2[(dt >= pd.Timestamp(inizio)) & (dt <= pd.Timestamp(fine)) & (m2["cane"] == c)]
        tot = sel[NUTRIENTI].sum()
        p = profili[profili["cane"] == c]
        if p.empty:
            col.caption("Imposta il profilo nella scheda Profili per vedere cosa manca.")
            col.dataframe(tot.round(1).rename("assunto").to_frame(),
                          use_container_width=True, height=ALTEZZA_TAB)
        else:
            obj = p.iloc[0][NUTRIENTI].astype(float) * giorni
            col.dataframe(tabella_obiettivi(tot, obj),
                          use_container_width=True, height=ALTEZZA_TAB)

# ---------- ALIMENTI ----------
with tab_alimenti:
    st.caption("Valori per 100 g: kcal, proteine/carboidrati/grassi/fibre in g, "
               "minerali in mg.")
    NUOVO = "➕ Nuovo alimento"
    scelta = st.selectbox("Alimento", [NUOVO] + alimenti["nome"].tolist(),
                          key="scelta_alimento")
    nuovo = scelta == NUOVO
    r = None if nuovo else alimenti[alimenti["nome"] == scelta].iloc[0]
    ra = st.session_state.setdefault("rn_alim", 0)
    nome = st.text_input("Nome", value="" if nuovo else scelta,
                         disabled=not nuovo, key=f"nome_{scelta}_{ra}")
    nota = st.text_input("Nota (es. crudo, cotto)",
                         value="" if nuovo else str(r["nota"]), key=f"nota_{scelta}_{ra}")
    vals = {}
    cols = st.columns(2)
    for i, n in enumerate(NUTRIENTI):
        vals[n] = campo(f"{n} ({UNITA.get(n, 'mg')})",
                        None if nuovo else float(r[n]),
                        key=f"{n}_{scelta}_{ra}", contenitore=cols[i % 2])

    def scrivi_alimenti(righe):
        w = scheda("alimenti", COL_ALIMENTI)
        w.clear()
        w.update(range_name="A1", values=[COL_ALIMENTI] + righe)
        st.cache_data.clear()

    if st.button("💾 Salva alimento", type="primary"):
        righe = alimenti[COL_ALIMENTI].values.tolist()
        riga = [nome.strip()] + [vals[n] for n in NUTRIENTI] + [nota]
        if not nome.strip():
            st.error("Scrivi il nome dell'alimento.")
        elif nuovo and nome.strip() in alimenti["nome"].values:
            st.error("Esiste già un alimento con questo nome: sceglilo dall'elenco.")
        else:
            if nuovo:
                righe.append(riga)
            else:
                righe[int(alimenti.index[alimenti["nome"] == scelta][0])] = riga
            scrivi_alimenti(righe)
            st.session_state.rn_alim += 1  # campi nuovi, senza i valori appena scritti
            st.toast("Alimento salvato")
            st.rerun()

    if not nuovo:
        st.divider()
        conf = st.checkbox("Confermo che voglio eliminare questo alimento",
                           key=f"conf_{scelta}")
        if st.button("🗑️ Elimina alimento", disabled=not conf):
            righe = alimenti[alimenti["nome"] != scelta][COL_ALIMENTI].values.tolist()
            scrivi_alimenti(righe)
            st.success("Alimento eliminato")
            st.rerun()

    st.divider()
    st.dataframe(alimenti, hide_index=True, use_container_width=True)

# ---------- PROFILI ----------
with tab_profili:
    st.caption("Fabbisogno giornaliero di ogni cane. Imposta tu i valori "
               "(meglio concordarli con il veterinario).")
    r = profili[profili["cane"] == cane]
    r = r.iloc[0] if not r.empty else None
    peso = campo("Peso (kg)",
                 float(r["peso_kg"]) if r is not None else None,
                 key=f"peso_{cane}")
    vals = {}
    cols = st.columns(2)
    for i, n in enumerate(NUTRIENTI):
        vals[n] = campo(f"{n} ({UNITA.get(n, 'mg')})",
                        float(r[n]) if r is not None else None,
                        key=f"{n}_{cane}", contenitore=cols[i % 2])
    if st.button(f"💾 Salva profilo di {cane}", type="primary"):
        righe = []
        for c in CANI:
            if c == cane:
                righe.append([c, peso] + [vals[n] for n in NUTRIENTI])
            else:  # l'altro cane resta com'è
                o = profili[profili["cane"] == c]
                if not o.empty:
                    riga_o = o.iloc[0]
                    righe.append([c, float(riga_o["peso_kg"])] +
                                 [float(riga_o[n]) for n in NUTRIENTI])
        w = scheda("profili", COL_PROFILI)
        w.clear()
        w.update(range_name="A1", values=[COL_PROFILI] + righe)
        st.cache_data.clear()
        st.toast(f"Profilo di {cane} salvato")
        st.rerun()

# ---------- STORICO ----------
with tab_storico:
    st.caption("Qui puoi correggere i pasti (tocca una cella) o eliminarli "
               "(spunta 'elimina'). Le modifiche si applicano solo dopo la conferma.")
    f = cane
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
