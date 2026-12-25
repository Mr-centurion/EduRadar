"""Offline Streamlit demo app reading synthetic fixture data only."""

import streamlit as st

from demo_data import (
    filter_and_sort_rows,
    format_excluded_table_rows,
    format_ranked_table_rows,
    load_fixture_data,
    rows_to_csv_bytes,
    rows_to_json_bytes,
)


def main() -> None:
    st.set_page_config(page_title="EduRadar Demo (Synthetic)", layout="wide")
    st.title("EduRadar — Commenter Ranking Demo")
    st.info("Demo on synthetic data. Live fetch is not enabled.")

    data = load_fixture_data()
    counts = data["counts"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", counts["total"])
    c2.metric("Scored", counts["scored"])
    c3.metric("Unscored", counts["unscored"])
    c4.metric("Excluded", counts["excluded"])

    main_rows = data["main_rows"]
    categories = ["All"] + sorted({str(r.get("category") or "") for r in main_rows if r.get("category")})
    confidences = ["All"] + sorted({str(r.get("confidence") or "") for r in main_rows if r.get("confidence")})
    source_posts = ["All"] + sorted({str(r.get("post_url") or "") for r in main_rows if r.get("post_url")})

    with st.sidebar:
        st.header("Filters")
        f_category = st.selectbox("Category", categories)
        f_confidence = st.selectbox("Confidence", confidences)
        f_post = st.selectbox("Source post", source_posts)
        f_min_score = st.slider("Min score", min_value=0, max_value=10, value=0)
        f_show_unscored = st.checkbox("Show unscored", value=True)

    filtered_raw = filter_and_sort_rows(
        main_rows,
        category=f_category,
        confidence=f_confidence,
        source_post=f_post,
        min_score=f_min_score if f_min_score > 0 else None,
        show_unscored=f_show_unscored,
    )
    ranked_table = format_ranked_table_rows(filtered_raw)

    st.subheader("Ranked commenters")
    if ranked_table:
        st.dataframe(ranked_table, use_container_width=True, hide_index=True)
    else:
        st.write("No rows match the selected filters.")

    dl1, dl2 = st.columns(2)
    dl1.download_button(
        "Download shown rows (CSV)",
        data=rows_to_csv_bytes(ranked_table),
        file_name="eduradar_demo_shown.csv",
        mime="text/csv",
        disabled=not ranked_table,
    )
    dl2.download_button(
        "Download shown rows (JSON)",
        data=rows_to_json_bytes(filtered_raw),
        file_name="eduradar_demo_shown.json",
        mime="application/json",
        disabled=not filtered_raw,
    )

    st.subheader("Excluded from ranking")
    excluded_table = format_excluded_table_rows(data["excluded_rows"])
    if excluded_table:
        st.dataframe(excluded_table, use_container_width=True, hide_index=True)
    else:
        st.write("No excluded rows.")


if __name__ == "__main__":
    main()
