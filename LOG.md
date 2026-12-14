# Experiment & Decision Log: EduRadar

## Setup
- Brief: EDXSO LinkedIn School Influencer Discovery Tool. Test phrase: "K12 B2B Sales"
- Date started: 2026-12-13

## Run 0: Post search
- Actor: harvestapi/linkedin-post-search (no cookies/login: CONFIRM on actor page and paste the line here: ______)
- Settings: query "K12 B2B Sales", max 20 posts, past month, sort by date, comments off, max cost $0.50
- Result: 20 posts returned. Cost: ______
- Finding 1: sort did NOT return date order. Fix: re-sort by `postedAt.timestamp` in code.
- Finding 2: most posts are job ads, so commenters are mostly job seekers/recruiters. Ranker must handle this.
- Finding 3: duplicate content across posts (founder + company page, same text). Fix: dedupe by content before selecting.

## Post selection rule
From the deduplicated results, take the 5 most recent posts that are about selling to schools, have >= 2 comments, and come from different authors.
Selected (see selected_posts.json): Nik Higgins 12-10 (6), Jetup 12-07 (6), Sarabjeet Kaur 12-02 (8), Elizabeth Mee 11-30 (8), Abhineet S. Srivastava 11-28 (2). Total displayed comments: 30.

## Experiment 1: Comment completeness
- Hypothesis: the comments actor captures >= 95% of each post's displayed comments.
- Procedure: run actor on the 5 post URLs with max comments empty; run `python count_check.py`; compare captured vs displayed per post.
- Actor chosen: jobscrawler/linkedin-post-comments   Pricing line: from $2.99 / 1,000 results   No-login/cookies line: ______
- Replies setting (default): ______
- Run cost: ______

| Post | Displayed | Captured rows | Unique commenters |
|---|---|---|---|
| Nik Higgins | 6 | 5 | 5 |
| Jetup | 6 | 3 | 3 |
| Sarabjeet Kaur | 8 | 7 | 7 |
| Elizabeth Mee | 8 | 8 | 8 |
| Abhineet S. Srivastava | 2 | 2 | 2 |
| **Total** | **30** | **25 (83%)** | **25** |

- Attempt 1 INVALID: URLs typed into search-phrase field of the post-search actor (it is phrase-only). Attempt 2 used the comments actor (valid).
- Cross-post commenters (same person on 2+ posts): 0
- Data quality: profile URL present? ___  headline present? ___  replies included? ___  post reference present? ___
- Result: hypothesis NOT confirmed. 83% overall; Jetup 50%.
- Data-quality findings: all headlines are the placeholder "Professional on LinkedIn"; actor.id identical on all 25 rows; comment ids repeat across posts (8 distinct for 25); Abhineet commented on his own post; name encoding corruption; proxy = residential/US (disclose).
- Pending before submission: (a) manually count comments on the Jetup post; (b) confirm whether Scrape Replies was on; (c) spot-check 3 profiles + 3 comments exist on LinkedIn.
- Conclusion (provisional): use this actor, show "captured X of Y" in the app and document the gap as a limitation. Headlines need a fuller profile mode or an enrichment step for top-ranked commenters.

## Experiment 1b
Experiment 1b: same actor, scrapeReplies on, profileScraperMode main, maxItems 0.
Result: 28 of 30 captured (93%); Nik 6/6, Jetup 4/6, Sarabjeet 8/8, Elizabeth 8/8, Abhineet 2/2.
Settings changed together, so the effect of each is not isolated. Output layout differs from run 1.
Actor page shows 1 total user and no ratings: unproven provider, verify manually.

## Open design question (answer in your own words before building the ranker)
A commenter on a K12 sales hiring post writes "interested, DM sent." Rank high or low for EDXSO, and why?
Answer: ______

## Mistakes / lessons
- (add as you go)
