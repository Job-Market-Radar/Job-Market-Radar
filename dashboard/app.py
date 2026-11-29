"""Job Market Radar dashboard. Talks only to the API, never to the database."""

import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import requests
import streamlit as st

API = os.environ.get("API_BASE_URL", "http://localhost:8001").rstrip("/")
ACCENT = "#22c55e"  # same green as the theme
REMOTE_OPTIONS = ["remote", "hybrid", "onsite", "unknown"]
SENIORITY_OPTIONS = ["intern", "junior", "mid", "senior", "lead", "unknown"]
WEEKS = 8
TOP_FOR_TREND = 5
MIN_POSTINGS_PER_WEEK = 10  # fewer than this and one posting swings the share wildly

st.set_page_config(page_title="Job Market Radar", page_icon="📡", layout="wide")


# ---------- Talking to the API (cached so clicks don't re-call it) ----------

@st.cache_data(ttl=600)
def get_json(path: str, params: tuple = ()) -> dict:
    """GET an API endpoint and return its JSON. params is a tuple so it can be cached."""
    response = requests.get(f"{API}{path}", params=list(params), timeout=30)
    response.raise_for_status()
    return response.json()


def count_jobs(**filters) -> int:
    """How many postings match these filters (asks /jobs for 1 item and reads 'total')."""
    return get_json("/jobs", tuple(sorted({**filters, "limit": 1}.items())))["total"]


def weekly_top_skills() -> pd.DataFrame:
    """Share of postings mentioning each top skill, week by week. Quiet weeks are left empty."""
    top = [item["skill"] for item in get_json("/stats/skills", (("limit", TOP_FOR_TREND),))["items"]]
    today = date.today()
    rows = []
    for weeks_back in range(WEEKS, 0, -1):
        start = today - timedelta(weeks=weeks_back)
        end = start + timedelta(weeks=1)
        week = get_json("/stats/skills", (("limit", 200), ("since", str(start)), ("until", str(end))))
        row = {"week": str(start)}
        if week["total_postings"] >= MIN_POSTINGS_PER_WEEK:
            shares = {item["skill"]: item["share"] for item in week["items"]}
            row.update({skill: shares.get(skill, 0.0) for skill in top})
        else:
            row.update({skill: None for skill in top})  # a gap in the line, not a fake 100%
        rows.append(row)
    return pd.DataFrame(rows).set_index("week")


# ---------- Small display helpers ----------

def bar_chart(data: pd.Series, value_title: str):
    """A horizontal green bar chart, biggest bar on top."""
    frame = data.rename_axis("name").reset_index(name="value")
    return (
        alt.Chart(frame)
        .mark_bar(color=ACCENT, cornerRadiusEnd=4)
        .encode(
            x=alt.X("value:Q", title=value_title),
            y=alt.Y("name:N", sort="-x", title=None),
            tooltip=["name", "value"],
        )
    )


def badges(skills: list[str], color: str) -> str:
    """Skills as colored tags, e.g. green for skills you have."""
    return " ".join(f":{color}-badge[{skill}]" for skill in skills) or "—"


# ---------- The page ----------

st.title("📡 Job Market Radar")
st.markdown(
    "**What tech jobs are asking for right now, and which ones fit you.** "
    "Postings from Remotive and Hacker News \"Who's Hiring\", collected daily and read by AI."
)

try:
    get_json("/health")
except requests.RequestException:
    st.error(f"Can't reach the API at {API}. Is it running?")
    st.stop()

stats = get_json("/stats/skills", (("limit", 15),))
remote_counts = pd.Series({option: count_jobs(remote=option) for option in REMOTE_OPTIONS})
newest = get_json("/jobs", (("limit", 1),))["items"]
top_skill = stats["items"][0] if stats["items"] else None

first, second, third, fourth = st.columns(4)
first.metric("Postings analysed", stats["total_postings"])
second.metric("Most wanted skill", top_skill["skill"] if top_skill else "—",
              help=f"Asked for in {top_skill['share']:.0%} of postings" if top_skill else None)
third.metric("Fully remote", f"{remote_counts['remote'] / max(remote_counts.sum(), 1):.0%}")
fourth.metric("Newest posting", str(newest[0]["posted_at"])[:10] if newest and newest[0].get("posted_at") else "—")

market_tab, cv_tab = st.tabs(["📊 Job market", "🎯 Match my CV"])

with market_tab:
    st.subheader("Most requested skills")
    shares = pd.Series({item["skill"]: round(item["share"] * 100) for item in stats["items"]})
    st.altair_chart(bar_chart(shares, "% of postings that ask for it"))

    left, right = st.columns(2)
    with left:
        st.subheader("Remote vs onsite")
        st.altair_chart(bar_chart(remote_counts, "Postings"))
    with right:
        st.subheader("Seniority")
        seniority_counts = pd.Series({option: count_jobs(seniority=option) for option in SENIORITY_OPTIONS})
        st.altair_chart(bar_chart(seniority_counts, "Postings"))

    st.subheader(f"Top {TOP_FOR_TREND} skills over the last {WEEKS} weeks")
    st.line_chart(weekly_top_skills(), y_label="Share of postings")
    st.caption(
        f"Weeks with fewer than {MIN_POSTINGS_PER_WEEK} postings are left out. Most postings so far come "
        "from one monthly Hacker News thread, so this chart fills up as the radar keeps running."
    )

with cv_tab:
    st.subheader("Which jobs fit your CV?")
    st.write("Upload your CV as a PDF. We find the closest jobs and show which of their skills you have "
             "and which you're missing. Your CV is not stored, only the match results.")
    uploaded = st.file_uploader("Your CV (PDF, max 5 MB)", type="pdf")

    if uploaded and st.button("Find my matches", type="primary"):
        with st.spinner("Reading your CV and searching jobs... (takes a few seconds)"):
            try:
                response = requests.post(
                    f"{API}/match-cv",
                    files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                    params={"limit": 10},
                    timeout=120,
                )
            except requests.RequestException:
                st.error("The API didn't answer. Try again in a minute.")
                st.stop()

        if response.status_code != 200:
            st.error(response.json().get("detail", "Something went wrong."))
            st.stop()

        result = response.json()
        st.markdown("**Skills found in your CV:** " + badges(result["cv_skills"], "blue"))
        st.caption("Jobs are ranked by how close the posting is to your CV in meaning, and how many of its skills you have.")

        for item in result["items"]:
            job = item["job"]
            title = job.get("title") or "(no title)"
            company = job.get("company") or "(no company)"
            location = job.get("location") or "location not stated"
            best = "  :violet-badge[Best match]" if item["rank"] == 1 else ""

            with st.container(border=True):
                info, score = st.columns([5, 1])
                with info:
                    st.markdown(f"#### #{item['rank']} · {title}{best}")
                    st.caption(f"{company} · {location} · {job.get('remote', 'unknown')}")
                    st.markdown("**You have:** " + badges(item["matching_skills"], "green"))
                    st.markdown("**Missing:** " + badges(item["missing_skills"], "red"))
                with score:
                    st.metric("Skills you have", f"{item['skill_overlap']:.0%}")
                    if job.get("url"):
                        st.link_button("Open ↗", job["url"])