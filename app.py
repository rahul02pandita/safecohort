"""SafeCohort demo screen:  streamlit run app.py"""
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from clinical.break_tests import PATIENTS, run_bad_inputs
from clinical.query import HBA1C, MINIMUM, TYPE_2_DIABETES, ClinicalData, QueryError

DATABASE = Path(os.environ.get("SAFECOHORT_DB", Path(__file__).parent / "output" / "clinical.db"))
ANY = "Any"

st.set_page_config(page_title="SafeCohort", layout="wide")
st.title("SafeCohort")
st.write("Messy patient files in. One clean, private dataset out. Synthetic patients only.")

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


@st.cache_data
def steps(version):
    """The research question, adding one condition at a time."""
    d = ClinicalData(DATABASE)
    metformin = dict(drug="metformin")
    diabetes = dict(metformin, diagnosis=TYPE_2_DIABETES)
    adult = dict(diabetes, min_age_at_drug_start=18)
    return [
        ("Took metformin", d.count_patients(**metformin)),
        ("and have type 2 diabetes", d.count_patients(**diabetes)),
        ("and were 18 or over at first metformin", d.count_patients(**adult)),
        ("and had HbA1c above 5.7% on a later day", d.research_question()),
    ]


def show_report(frame):
    # Only convert columns containing suppressed counts. Other numbers stay sortable.
    for column in frame.columns:
        if frame[column].isna().any():
            frame[column] = frame[column].astype("Int64").astype("string").fillna("Refused")
    st.dataframe(frame, hide_index=True, width="stretch")


version = (str(DATABASE.resolve()), DATABASE.stat().st_mtime_ns)
answer_tab, ask_tab, cleaning_tab, break_tab = st.tabs(["Answer", "Ask", "Data cleaning", "Break it"])

with answer_tab:
    funnel = steps(version)
    final = funnel[-1][1]
    st.metric("Adults with type 2 diabetes whose HbA1c was above 5.7% after starting metformin",
              "Refused" if final.refused else f"{final.count:,} patients")
    if final.refused:
        st.warning(final.message)
    shown = pd.DataFrame([(label, a.count) for label, a in funnel if not a.refused], columns=["Step", "Patients"])
    if len(shown):
        st.subheader("How we got there")
        chart = px.bar(shown, x="Patients", y="Step", orientation="h", text="Patients",
                       color_discrete_sequence=["#2a78d6"])
        chart.update_traces(width=0.5, textposition="outside", cliponaxis=False, marker_cornerradius=4,
                            hovertemplate="%{y}: %{x} patients<extra></extra>")
        chart.update_xaxes(visible=False, range=[0, shown["Patients"].max() * 1.1])
        chart.update_yaxes(title=None, autorange="reversed", ticksuffix="  ", tickfont_size=14)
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
            result = data.count_patients(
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
    st.caption(f"Counts under {MINIMUM}, including zero, are always refused with the same message.")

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
    st.write(f"Five bad inputs, tested live on {PATIENTS} invented patients. This is sample data, not the hackathon files.")
    if st.button("Run the bad inputs", type="primary"):
        with st.spinner("Running the pipeline on each bad input"):
            st.session_state["bad_inputs"] = run_bad_inputs()
    for r in st.session_state.get("bad_inputs", []):
        with st.container(border=True):
            st.markdown(f"**{r['test']}**: {'handled' if r['passed'] else 'NOT handled'}")
            st.write(f"Input: {r['input']}")
            st.write(f"Response: {r['response']}")
            if r["answer_after"] is not None:
                st.write(f"Research answer: {r['answer_before']} before, {r['answer_after']} after")
