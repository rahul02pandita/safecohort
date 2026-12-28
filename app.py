"""SafeCohort demo screen:  streamlit run app.py"""
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from clinical.break_tests import PATIENTS, run_bad_inputs
from clinical.query import HBA1C, MINIMUM, RESEARCH_QUESTION, TYPE_2_DIABETES, ClinicalData, QueryError
from clinical.session import ResearchSession

DATABASE = Path(os.environ.get("SAFECOHORT_DB", Path(__file__).parent / "output" / "clinical.db"))
ANY = "Any"

st.set_page_config(page_title="SafeCohort", layout="wide")
# Looks only. Colours and fonts are in .streamlit/config.toml.
st.html("""<style>
.block-container {max-width: 1150px; padding-top: 4rem}
.stAppDeployButton, [data-testid="stAppDeployButton"] {display: none}
.hero {background: linear-gradient(110deg, #12355b, #1f6fb2); border-radius: 16px; padding: 1.5rem 2rem; color: white}
.hero h1 {color: white; font-size: 2.5rem; margin: 0; padding: 0}
.hero p {margin: .3rem 0 0; font-size: 1.1rem; color: #e3effa}
[data-testid="stTab"] p, button[data-baseweb="tab"] p {font-size: 1.1rem; font-weight: 600}
.st-key-answer {background: #c5daee; border-left: 6px solid #1f6fb2; border-radius: 12px; padding: 1.1rem 1.5rem}
.st-key-answer [data-testid="stMetricValue"] {font-size: 3.4rem; font-weight: 700; color: #12355b}
.st-key-answer [data-testid="stMetricLabel"] p {font-size: 1.1rem}
[data-testid="stCaptionContainer"] {color: #3d5168; opacity: 1}
</style>
<div class="hero"><h1>SafeCohort</h1>
<p>Messy patient files in. One clean, private dataset out. Synthetic patients only.</p></div>""")

try:
    data = ClinicalData(DATABASE)
except FileNotFoundError:
    st.info("There is no dataset yet. Run this first:")
    st.code("python run_pipeline.py --data <folder with the four CSV files>")
    st.stop()


@st.cache_data
def load(name, version):
    """Remember slow answers until the dataset file changes."""
    return getattr(ClinicalData(DATABASE), name)()


def steps(session):
    """The research question, adding one condition at a time. These answers count as already given."""
    final = session.count_patients(**RESEARCH_QUESTION)  # asked first, so no other step can block it
    metformin = dict(drug="metformin")
    diabetes = dict(metformin, diagnosis=TYPE_2_DIABETES)
    adult = dict(diabetes, min_age_at_drug_start=18)
    return [
        ("Took metformin", session.count_patients(**metformin)),
        ("and have type 2 diabetes", session.count_patients(**diabetes)),
        ("and were 18 or over at first metformin", session.count_patients(**adult)),
        ("and had HbA1c above 5.7% on a later day", final),
    ]


def show_report(frame):
    # Only convert columns containing suppressed counts. Other numbers stay sortable.
    for column in frame.columns:
        if frame[column].isna().any():
            frame[column] = frame[column].astype("Int64").astype("string").fillna("Refused")
    numbers = {c: st.column_config.NumberColumn(format="localized") for c in frame.select_dtypes("number")}
    st.dataframe(frame, hide_index=True, width="stretch", column_config=numbers)


version = (str(DATABASE.resolve()), DATABASE.stat().st_mtime_ns)
if st.session_state.get("version") != version:  # a new visitor, or a new dataset
    session = ResearchSession(data)
    st.session_state.update(version=version, session=session, steps=steps(session))
session = st.session_state["session"]
answer_tab, ask_tab, cleaning_tab, break_tab = st.tabs(["Answer", "Ask", "Data cleaning", "Break it"])

with answer_tab:
    funnel = st.session_state["steps"]
    final = funnel[-1][1]
    with st.container(key="answer"):
        st.metric("Adults with type 2 diabetes whose HbA1c was above 5.7% after starting metformin",
                  "Refused" if final.refused else f"{final.count:,} patients")
    if final.refused:
        st.warning(final.message)
    rows_in = [row[1] for row in load("file_report", version)]
    cards = st.columns(3)
    cards[0].metric("Rows checked", "Refused" if None in rows_in else f"{sum(rows_in):,}", border=True)
    cards[1].metric("Patient records shown", "None", border=True)
    cards[2].metric("Smallest count allowed", f"{MINIMUM} patients", border=True)
    shown = pd.DataFrame([(label, a.count) for label, a in funnel if not a.refused], columns=["Step", "Patients"])
    if len(shown):
        st.subheader("How we got there")
        chart = px.bar(shown, x="Patients", y="Step", orientation="h", text="Patients",
                       color_discrete_sequence=["#1f6fb2"])
        chart.update_traces(width=0.5, textposition="outside", cliponaxis=False, textfont=dict(size=15, color="#14273d"), marker_cornerradius=4,
                            hovertemplate="%{y}: %{x} patients<extra></extra>")
        chart.update_xaxes(visible=False, range=[0, shown["Patients"].max() * 1.1])
        chart.update_yaxes(title=None, autorange="reversed", ticksuffix="  ", tickfont=dict(size=14, color="#14273d"))
        chart.update_layout(height=280, margin=dict(l=0, r=0, t=0, b=0), plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(chart, width="stretch", config={"displayModeBar": False})
    st.caption("First metformin date = earliest prescription. The HbA1c test must be on a later calendar day.")

with ask_tab:
    st.write("Choose what patients must have in common. You get a count, never a patient record.")
    diagnoses = dict(load("diagnoses", version))
    labs = {code: (name, unit) for code, name, unit in load("labs", version)}
    left, middle, right = st.columns(3)
    with left:
        diagnosis = st.selectbox("Diagnosis", [ANY, *diagnoses], format_func=lambda c: diagnoses.get(c, c),
                                 index=[ANY, *diagnoses].index(TYPE_2_DIABETES) if TYPE_2_DIABETES in diagnoses else 0)
        sex = st.selectbox("Sex", [ANY, "F", "M"])
    with middle:
        drugs = [ANY, *load("drugs", version)]
        drug = st.selectbox("Drug", drugs, index=drugs.index("metformin") if "metformin" in drugs else 0)
        adults = st.checkbox("18 or over when the drug was first taken", disabled=drug == ANY)
    with right:
        lab = st.selectbox("Lab test", [ANY, *labs], format_func=lambda c: labs[c][0] if c in labs else c,
                           index=[ANY, *labs].index(HBA1C) if HBA1C in labs else 0)
        compare = st.selectbox("Result is", [">", ">=", "<", "<="], disabled=lab == ANY)
        value = st.number_input(f"Value ({labs[lab][1]})" if lab in labs else "Value", value=5.7, step=0.1,
                                format="%.1f", disabled=lab == ANY)
        later = st.checkbox("Test was after the drug was first taken", disabled=ANY in (lab, drug))
    if st.button("Count patients", type="primary"):
        try:
            result = session.count_patients(
                diagnosis=None if diagnosis == ANY else diagnosis,
                drug=None if drug == ANY else drug,
                lab=None if lab == ANY else lab,
                compare=">" if lab == ANY else compare,
                value=None if lab == ANY else value,
                lab_after_drug_start=later and ANY not in (lab, drug),
                min_age_at_drug_start=18 if adults and drug != ANY else None,
                sex=None if sex == ANY else sex)
            (st.error if result.refused else st.success)(result.message)
        except QueryError as error:
            st.warning(str(error))
    st.caption(f"Counts under {MINIMUM}, including zero, are always refused with the same message. "
               f"New answers are also checked against the {session.answers_given} different groups already counted "
               "on this screen, including those on the Answer tab.")

with cleaning_tab:
    st.subheader("Every row is accounted for")
    files = pd.DataFrame(load("file_report", version), columns=["File", "Rows in", "Kept", "Rejected", "Removed"])
    show_report(files)
    st.subheader("What we changed, and why")
    reasons = pd.DataFrame(load("reason_report", version), columns=["File", "Action", "Rule", "Rows", "Reason"])
    show_report(reasons[["Rows", "Action", "File", "Reason"]])
    st.caption("Rejected and removed rows are left out. Corrected and flagged rows are kept.")
    st.subheader("Put into one standard form")
    standard = pd.DataFrame(load("normalized_report", version), columns=["File", "Change", "Rows"])
    show_report(standard[["Rows", "File", "Change"]])

with break_tab:
    st.write(f"Six bad inputs, tested live on {PATIENTS} invented patients. This is sample data, not the hackathon files.")
    if st.button("Run the bad inputs", type="primary"):
        with st.spinner("Running the pipeline on each bad input"):
            st.session_state["bad_inputs"] = run_bad_inputs()
    for r in st.session_state.get("bad_inputs", []):
        with st.container(border=True):
            badge = ":green-badge[:material/check: Passed]" if r["passed"] else ":red-badge[:material/close: Failed]"
            st.markdown(f"{badge} **{r['test']}**: {'handled' if r['passed'] else 'NOT handled'}")
            st.write(f"Input: {r['input']}")
            st.write(f"Response: {r['response']}")
            if r["answer_after"] is not None:
                st.write(f"Research answer: {r['answer_before']} before, {r['answer_after']} after")
