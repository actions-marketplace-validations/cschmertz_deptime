**Uses:** 7419 (340 break, 7079 work) in 531 upgrades of the 2026-11h holdout.


### Abstentions count as not flagged

How a check on a pull request behaves: an answer that isn't `breaks` doesn't fail it.

| Answered by | Breaks found (recall) | Working uses flagged | Precision | Abstained |
|---|---|---|---|---|
| DepTime `check_symbols`, first run | 98.8% (336/340; 97.0-99.5) | 0.0% (2/7079; 0.0-0.1) | 99.4% (336/338; 97.9-99.8) | - |
| DepTime `diff_versions`, first run | 99.4% (338/340; 97.9-99.8) | 0.0% (3/7079; 0.0-0.1) | 99.1% (338/341; 97.4-99.7) | - |
| Rule: everything works | 0.0% (0/340; 0.0-1.1) | 0.0% (0/7079; 0.0-0.1) | - | - |
| Rule: breaks when the first number differs | 92.1% (313/340; 88.7-94.5) | 38.5% (2728/7079; 37.4-39.7) | 10.3% (313/3041; 9.3-11.4) | - |
| Rule: breaks when the series differs (0.x: the second number) | 97.1% (330/340; 94.7-98.4) | 52.4% (3708/7079; 51.2-53.5) | 8.2% (330/4038; 7.4-9.1) | - |

### Abstentions apart

As the holdout's own results count them (`../../holdout/score.py`).

| Answered by | Breaks found (recall) | Working uses flagged | Precision | Abstained |
|---|---|---|---|---|
| DepTime `check_symbols`, first run | 100.0% (336/336; 98.9-100.0) | 0.0% (2/6918; 0.0-0.1) | 99.4% (336/338; 97.9-99.8) | 4 breaks, 161 works |
| DepTime `diff_versions`, first run | 99.4% (338/340; 97.9-99.8) | 0.0% (3/7079; 0.0-0.1) | 99.1% (338/341; 97.4-99.7) | 0 breaks, 0 works |
| Rule: everything works | 0.0% (0/340; 0.0-1.1) | 0.0% (0/7079; 0.0-0.1) | - | 0 breaks, 0 works |
| Rule: breaks when the first number differs | 92.1% (313/340; 88.7-94.5) | 38.5% (2728/7079; 37.4-39.7) | 10.3% (313/3041; 9.3-11.4) | 0 breaks, 0 works |
| Rule: breaks when the series differs (0.x: the second number) | 97.1% (330/340; 94.7-98.4) | 52.4% (3708/7079; 51.2-53.5) | 8.2% (330/4038; 7.4-9.1) | 0 breaks, 0 works |

Rates with 95% Wilson intervals. Uses within one project aren't independent, so the intervals are narrower than they should be; the per-upgrade table is the check on that.

### Per upgrade

| Answered by | Upgrades where every use works, with a false alarm | Upgrades with a break, at least one found |
|---|---|---|
| DepTime `check_symbols`, first run | 0.4% (2/476; 0.1-1.5) | 98.2% (54/55; 90.4-99.7) |
| DepTime `diff_versions`, first run | 0.6% (3/476; 0.2-1.8) | 98.2% (54/55; 90.4-99.7) |
| Rule: everything works | 0.0% (0/476; 0.0-0.8) | 0.0% (0/55; 0.0-6.5) |
| Rule: breaks when the first number differs | 41.8% (199/476; 37.5-46.3) | 83.6% (46/55; 71.7-91.1) |
| Rule: breaks when the series differs (0.x: the second number) | 55.5% (264/476; 51.0-59.9) | 90.9% (50/55; 80.4-96.1) |

### Splits (fixed in advance; abstentions count as not flagged)

Each cell is the breaks found, then the working uses flagged.

**The newer of the two releases**, by its upload to PyPI (`released.json`), against the training cutoff:

| newer_release | uses (breaks/works) | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| by 2026-06-30 | 319 (8/311) | 100.0% (8/8; 67.6-100.0); flagged 0.0% (0/311; 0.0-1.2) | 100.0% (8/8; 67.6-100.0); flagged 0.0% (0/311; 0.0-1.2) | 0.0% (0/8; 0.0-32.4); flagged 0.0% (0/311; 0.0-1.2) | 12.5% (1/8; 2.2-47.1); flagged 20.9% (65/311; 16.8-25.8) | 100.0% (8/8; 67.6-100.0); flagged 62.4% (194/311; 56.9-67.6) |
| from 2026-07-01 (after the cutoff) | 7100 (332/6768) | 98.8% (328/332; 96.9-99.5); flagged 0.0% (2/6768; 0.0-0.1) | 99.4% (330/332; 97.8-99.8); flagged 0.0% (3/6768; 0.0-0.1) | 0.0% (0/332; 0.0-1.1); flagged 0.0% (0/6768; 0.0-0.1) | 94.0% (312/332; 90.9-96.1); flagged 39.3% (2663/6768; 38.2-40.5) | 97.0% (322/332; 94.5-98.4); flagged 51.9% (3514/6768; 50.7-53.1) |

**Whether the release series differs** (the first number, or the first two below 1.0), which the question shows:

| series | uses (breaks/works) | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| differs | 4038 (330/3708) | 98.8% (326/330; 96.9-99.5); flagged 0.1% (2/3708; 0.0-0.2) | 99.4% (328/330; 97.8-99.8); flagged 0.1% (2/3708; 0.0-0.2) | 0.0% (0/330; 0.0-1.2); flagged 0.0% (0/3708; 0.0-0.1) | 94.8% (313/330; 91.9-96.8); flagged 73.6% (2728/3708; 72.1-75.0) | 100.0% (330/330; 98.8-100.0); flagged 100.0% (3708/3708; 99.9-100.0) |
| same | 3381 (10/3371) | 100.0% (10/10; 72.2-100.0); flagged 0.0% (0/3371; 0.0-0.1) | 100.0% (10/10; 72.2-100.0); flagged 0.0% (1/3371; 0.0-0.2) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/3371; 0.0-0.1) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/3371; 0.0-0.1) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/3371; 0.0-0.1) |

**Change type of each break** (breaks found):

| change | breaks | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| param_removed | 12 | 100.0% (12/12; 75.7-100.0) | 100.0% (12/12; 75.7-100.0) | 0.0% (0/12; 0.0-24.3) | 100.0% (12/12; 75.7-100.0) | 100.0% (12/12; 75.7-100.0) |
| removed | 328 | 98.8% (324/328; 96.9-99.5) | 99.4% (326/328; 97.8-99.8) | 0.0% (0/328; 0.0-1.2) | 91.8% (301/328; 88.3-94.3) | 97.0% (318/328; 94.5-98.3) |

By the protocol, a group's breaks found is read only with at least 10 breaks, and its working uses flagged only with at least 100 working uses; below that the counts are shown and nothing is concluded.

**Coverage group** (the seven packages added from 2026-11-23 against the 53 covered before):

| coverage group | uses (breaks/works) | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| the 53 covered before | 6939 (340/6599) | 98.8% (336/340; 97.0-99.5); flagged 0.0% (2/6599; 0.0-0.1) | 99.4% (338/340; 97.9-99.8); flagged 0.0% (3/6599; 0.0-0.1) | 0.0% (0/340; 0.0-1.1); flagged 0.0% (0/6599; 0.0-0.1) | 92.1% (313/340; 88.7-94.5); flagged 35.0% (2309/6599; 33.8-36.1) | 97.1% (330/340; 94.7-98.4); flagged 49.1% (3241/6599; 47.9-50.3) |
| the 7 added from 2026-11-23 | 480 (0/480) | -; flagged 0.0% (0/480; 0.0-0.8) | -; flagged 0.0% (0/480; 0.0-0.8) | -; flagged 0.0% (0/480; 0.0-0.8) | -; flagged 87.3% (419/480; 84.0-90.0) | -; flagged 97.3% (467/480; 95.4-98.4) |

**Tier:**

| tier | uses (breaks/works) | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| A | 3209 (328/2881) | 98.8% (324/328; 96.9-99.5); flagged 0.1% (2/2881; 0.0-0.3) | 99.4% (326/328; 97.8-99.8); flagged 0.1% (2/2881; 0.0-0.3) | 0.0% (0/328; 0.0-1.2); flagged 0.0% (0/2881; 0.0-0.1) | 91.8% (301/328; 88.3-94.3); flagged 41.3% (1190/2881; 39.5-43.1) | 97.0% (318/328; 94.5-98.3); flagged 58.2% (1676/2881; 56.4-60.0) |
| B | 4210 (12/4198) | 100.0% (12/12; 75.7-100.0); flagged 0.0% (0/4198; 0.0-0.1) | 100.0% (12/12; 75.7-100.0); flagged 0.0% (1/4198; 0.0-0.1) | 0.0% (0/12; 0.0-24.3); flagged 0.0% (0/4198; 0.0-0.1) | 100.0% (12/12; 75.7-100.0); flagged 36.6% (1538/4198; 35.2-38.1) | 100.0% (12/12; 75.7-100.0); flagged 48.4% (2032/4198; 46.9-49.9) |

**Without langchain** (7226 uses: 156 break, 7070 work, in 521 upgrades):

| Answered by | Breaks found (recall) | Working uses flagged | Precision | Abstained |
|---|---|---|---|---|
| DepTime `check_symbols`, first run | 97.4% (152/156; 93.6-99.0) | 0.0% (2/7070; 0.0-0.1) | 98.7% (152/154; 95.4-99.6) | - |
| DepTime `diff_versions`, first run | 98.7% (154/156; 95.4-99.6) | 0.0% (3/7070; 0.0-0.1) | 98.1% (154/157; 94.5-99.3) | - |
| Rule: everything works | 0.0% (0/156; 0.0-2.4) | 0.0% (0/7070; 0.0-0.1) | - | - |
| Rule: breaks when the first number differs | 82.7% (129/156; 76.0-87.8) | 38.5% (2722/7070; 37.4-39.6) | 4.5% (129/2851; 3.8-5.4) | - |
| Rule: breaks when the series differs (0.x: the second number) | 93.6% (146/156; 88.6-96.5) | 52.4% (3702/7070; 51.2-53.5) | 3.8% (146/3848; 3.2-4.4) | - |

| Answered by | Upgrades where every use works, with a false alarm | Upgrades with a break, at least one found |
|---|---|---|
| DepTime `check_symbols`, first run | 0.4% (2/475; 0.1-1.5) | 97.8% (45/46; 88.7-99.6) |
| DepTime `diff_versions`, first run | 0.6% (3/475; 0.2-1.8) | 97.8% (45/46; 88.7-99.6) |
| Rule: everything works | 0.0% (0/475; 0.0-0.8) | 0.0% (0/46; 0.0-7.7) |
| Rule: breaks when the first number differs | 41.9% (199/475; 37.5-46.4) | 80.4% (37/46; 66.8-89.3) |
| Rule: breaks when the series differs (0.x: the second number) | 55.6% (264/475; 51.1-60.0) | 89.1% (41/46; 77.0-95.3) |

**Package:**

| package | uses (breaks/works) | DepTime `check_symbols`, first run | DepTime `diff_versions`, first run | Rule: everything works | Rule: breaks when the first number differs | Rule: breaks when the series differs (0.x: the second number) |
|---|---|---|---|---|---|---|
| aiohttp | 78 (0/78) | -; flagged 0.0% (0/78; 0.0-4.7) | -; flagged 0.0% (0/78; 0.0-4.7) | -; flagged 0.0% (0/78; 0.0-4.7) | -; flagged 0.0% (0/78; 0.0-4.7) | -; flagged 0.0% (0/78; 0.0-4.7) |
| anthropic | 38 (2/36) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/36; 0.0-9.6) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/36; 0.0-9.6) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/36; 0.0-9.6) | 100.0% (2/2; 34.2-100.0); flagged 75.0% (27/36; 58.9-86.2) | 100.0% (2/2; 34.2-100.0); flagged 75.0% (27/36; 58.9-86.2) |
| celery | 56 (0/56) | -; flagged 0.0% (0/56; 0.0-6.4) | -; flagged 0.0% (0/56; 0.0-6.4) | -; flagged 0.0% (0/56; 0.0-6.4) | -; flagged 0.0% (0/56; 0.0-6.4) | -; flagged 0.0% (0/56; 0.0-6.4) |
| chromadb | 42 (1/41) | 100.0% (1/1; 20.7-100.0); flagged 0.0% (0/41; 0.0-8.6) | 100.0% (1/1; 20.7-100.0); flagged 0.0% (0/41; 0.0-8.6) | 0.0% (0/1; 0.0-79.3); flagged 0.0% (0/41; 0.0-8.6) | 100.0% (1/1; 20.7-100.0); flagged 85.4% (35/41; 71.6-93.1) | 100.0% (1/1; 20.7-100.0); flagged 85.4% (35/41; 71.6-93.1) |
| click | 21 (0/21) | -; flagged 0.0% (0/21; 0.0-15.5) | -; flagged 4.8% (1/21; 0.8-22.7) | -; flagged 0.0% (0/21; 0.0-15.5) | -; flagged 0.0% (0/21; 0.0-15.5) | -; flagged 0.0% (0/21; 0.0-15.5) |
| crewai | 104 (0/104) | -; flagged 0.0% (0/104; 0.0-3.6) | -; flagged 0.0% (0/104; 0.0-3.6) | -; flagged 0.0% (0/104; 0.0-3.6) | -; flagged 88.5% (92/104; 80.9-93.3) | -; flagged 88.5% (92/104; 80.9-93.3) |
| cryptography | 167 (0/167) | -; flagged 0.0% (0/167; 0.0-2.2) | -; flagged 0.0% (0/167; 0.0-2.2) | -; flagged 0.0% (0/167; 0.0-2.2) | -; flagged 92.2% (154/167; 87.1-95.4) | -; flagged 92.2% (154/167; 87.1-95.4) |
| django | 251 (0/251) | -; flagged 0.0% (0/251; 0.0-1.5) | -; flagged 0.0% (0/251; 0.0-1.5) | -; flagged 0.0% (0/251; 0.0-1.5) | -; flagged 46.6% (117/251; 40.5-52.8) | -; flagged 46.6% (117/251; 40.5-52.8) |
| dspy | 142 (4/138) | 100.0% (4/4; 51.0-100.0); flagged 0.0% (0/138; 0.0-2.7) | 100.0% (4/4; 51.0-100.0); flagged 0.0% (0/138; 0.0-2.7) | 0.0% (0/4; 0.0-49.0); flagged 0.0% (0/138; 0.0-2.7) | 50.0% (2/4; 15.0-85.0); flagged 46.4% (64/138; 38.3-54.7) | 50.0% (2/4; 15.0-85.0); flagged 46.4% (64/138; 38.3-54.7) |
| fastapi | 209 (0/209) | -; flagged 0.0% (0/209; 0.0-1.8) | -; flagged 0.0% (0/209; 0.0-1.8) | -; flagged 0.0% (0/209; 0.0-1.8) | -; flagged 0.0% (0/209; 0.0-1.8) | -; flagged 100.0% (209/209; 98.2-100.0) |
| fastmcp | 93 (2/91) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/91; 0.0-4.1) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/91; 0.0-4.1) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/91; 0.0-4.1) | 100.0% (2/2; 34.2-100.0); flagged 92.3% (84/91; 85.0-96.2) | 100.0% (2/2; 34.2-100.0); flagged 92.3% (84/91; 85.0-96.2) |
| flask | 105 (0/105) | -; flagged 0.0% (0/105; 0.0-3.5) | -; flagged 0.0% (0/105; 0.0-3.5) | -; flagged 0.0% (0/105; 0.0-3.5) | -; flagged 28.6% (30/105; 20.8-37.8) | -; flagged 28.6% (30/105; 20.8-37.8) |
| google-genai | 112 (0/112) | -; flagged 0.0% (0/112; 0.0-3.3) | -; flagged 0.0% (0/112; 0.0-3.3) | -; flagged 0.0% (0/112; 0.0-3.3) | -; flagged 100.0% (112/112; 96.7-100.0) | -; flagged 100.0% (112/112; 96.7-100.0) |
| google-generativeai | 66 (0/66) | -; flagged 0.0% (0/66; 0.0-5.5) | -; flagged 0.0% (0/66; 0.0-5.5) | -; flagged 0.0% (0/66; 0.0-5.5) | -; flagged 0.0% (0/66; 0.0-5.5) | -; flagged 45.5% (30/66; 34.0-57.4) |
| gradio | 326 (9/317) | 100.0% (9/9; 70.1-100.0); flagged 0.0% (0/317; 0.0-1.2) | 100.0% (9/9; 70.1-100.0); flagged 0.0% (0/317; 0.0-1.2) | 0.0% (0/9; 0.0-29.9); flagged 0.0% (0/317; 0.0-1.2) | 100.0% (9/9; 70.1-100.0); flagged 100.0% (317/317; 98.8-100.0) | 100.0% (9/9; 70.1-100.0); flagged 100.0% (317/317; 98.8-100.0) |
| gunicorn | 5 (0/5) | -; flagged 0.0% (0/5; 0.0-43.4) | -; flagged 0.0% (0/5; 0.0-43.4) | -; flagged 0.0% (0/5; 0.0-43.4) | -; flagged 100.0% (5/5; 56.6-100.0) | -; flagged 100.0% (5/5; 56.6-100.0) |
| httpx | 168 (0/168) | -; flagged 0.0% (0/168; 0.0-2.2) | -; flagged 0.0% (0/168; 0.0-2.2) | -; flagged 0.0% (0/168; 0.0-2.2) | -; flagged 0.0% (0/168; 0.0-2.2) | -; flagged 100.0% (168/168; 97.8-100.0) |
| huggingface-hub | 117 (3/114) | 100.0% (3/3; 43.8-100.0); flagged 0.0% (0/114; 0.0-3.3) | 100.0% (3/3; 43.8-100.0); flagged 0.0% (0/114; 0.0-3.3) | 0.0% (0/3; 0.0-56.2); flagged 0.0% (0/114; 0.0-3.3) | 100.0% (3/3; 43.8-100.0); flagged 100.0% (114/114; 96.7-100.0) | 100.0% (3/3; 43.8-100.0); flagged 100.0% (114/114; 96.7-100.0) |
| instructor | 39 (3/36) | 100.0% (3/3; 43.8-100.0); flagged 0.0% (0/36; 0.0-9.6) | 100.0% (3/3; 43.8-100.0); flagged 0.0% (0/36; 0.0-9.6) | 0.0% (0/3; 0.0-56.2); flagged 0.0% (0/36; 0.0-9.6) | 0.0% (0/3; 0.0-56.2); flagged 0.0% (0/36; 0.0-9.6) | 0.0% (0/3; 0.0-56.2); flagged 0.0% (0/36; 0.0-9.6) |
| langchain | 193 (184/9) | 100.0% (184/184; 98.0-100.0); flagged 0.0% (0/9; 0.0-29.9) | 100.0% (184/184; 98.0-100.0); flagged 0.0% (0/9; 0.0-29.9) | 0.0% (0/184; 0.0-2.0); flagged 0.0% (0/9; 0.0-29.9) | 100.0% (184/184; 98.0-100.0); flagged 66.7% (6/9; 35.4-87.9) | 100.0% (184/184; 98.0-100.0); flagged 66.7% (6/9; 35.4-87.9) |
| langchain-community | 106 (7/99) | 100.0% (7/7; 64.6-100.0); flagged 0.0% (0/99; 0.0-3.7) | 100.0% (7/7; 64.6-100.0); flagged 0.0% (0/99; 0.0-3.7) | 0.0% (0/7; 0.0-35.4); flagged 0.0% (0/99; 0.0-3.7) | 0.0% (0/7; 0.0-35.4); flagged 0.0% (0/99; 0.0-3.7) | 100.0% (7/7; 64.6-100.0); flagged 100.0% (99/99; 96.3-100.0) |
| langchain-core | 176 (5/171) | 100.0% (5/5; 56.6-100.0); flagged 0.0% (0/171; 0.0-2.2) | 100.0% (5/5; 56.6-100.0); flagged 0.0% (0/171; 0.0-2.2) | 0.0% (0/5; 0.0-43.4); flagged 0.0% (0/171; 0.0-2.2) | 100.0% (5/5; 56.6-100.0); flagged 48.5% (83/171; 41.2-56.0) | 100.0% (5/5; 56.6-100.0); flagged 48.5% (83/171; 41.2-56.0) |
| langchain-openai | 49 (0/49) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 36.7% (18/49; 24.7-50.7) | -; flagged 36.7% (18/49; 24.7-50.7) |
| langgraph | 153 (2/151) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/151; 0.0-2.5) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/151; 0.0-2.5) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/151; 0.0-2.5) | 100.0% (2/2; 34.2-100.0); flagged 65.6% (99/151; 57.7-72.7) | 100.0% (2/2; 34.2-100.0); flagged 65.6% (99/151; 57.7-72.7) |
| litellm | 79 (0/79) | -; flagged 0.0% (0/79; 0.0-4.6) | -; flagged 0.0% (0/79; 0.0-4.6) | -; flagged 0.0% (0/79; 0.0-4.6) | -; flagged 0.0% (0/79; 0.0-4.6) | -; flagged 0.0% (0/79; 0.0-4.6) |
| llama-index-core | 213 (10/203) | 80.0% (8/10; 49.0-94.3); flagged 0.0% (0/203; 0.0-1.9) | 100.0% (10/10; 72.2-100.0); flagged 0.0% (0/203; 0.0-1.9) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/203; 0.0-1.9) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/203; 0.0-1.9) | 100.0% (10/10; 72.2-100.0); flagged 47.3% (96/203; 40.5-54.1) |
| matplotlib | 203 (0/203) | -; flagged 0.0% (0/203; 0.0-1.9) | -; flagged 0.0% (0/203; 0.0-1.9) | -; flagged 0.0% (0/203; 0.0-1.9) | -; flagged 0.0% (0/203; 0.0-1.9) | -; flagged 0.0% (0/203; 0.0-1.9) |
| mcp | 194 (46/148) | 100.0% (46/46; 92.3-100.0); flagged 0.0% (0/148; 0.0-2.5) | 100.0% (46/46; 92.3-100.0); flagged 0.0% (0/148; 0.0-2.5) | 0.0% (0/46; 0.0-7.7); flagged 0.0% (0/148; 0.0-2.5) | 100.0% (46/46; 92.3-100.0); flagged 62.8% (93/148; 54.8-70.2) | 100.0% (46/46; 92.3-100.0); flagged 62.8% (93/148; 54.8-70.2) |
| mistralai | 55 (40/15) | 100.0% (40/40; 91.2-100.0); flagged 0.0% (0/15; 0.0-20.4) | 100.0% (40/40; 91.2-100.0); flagged 0.0% (0/15; 0.0-20.4) | 0.0% (0/40; 0.0-8.8); flagged 0.0% (0/15; 0.0-20.4) | 100.0% (40/40; 91.2-100.0); flagged 100.0% (15/15; 79.6-100.0) | 100.0% (40/40; 91.2-100.0); flagged 100.0% (15/15; 79.6-100.0) |
| numpy | 197 (2/195) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/195; 0.0-1.9) | 100.0% (2/2; 34.2-100.0); flagged 0.0% (0/195; 0.0-1.9) | 0.0% (0/2; 0.0-65.8); flagged 0.0% (0/195; 0.0-1.9) | 100.0% (2/2; 34.2-100.0); flagged 69.7% (136/195; 63.0-75.8) | 100.0% (2/2; 34.2-100.0); flagged 69.7% (136/195; 63.0-75.8) |
| ollama | 58 (0/58) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 75.9% (44/58; 63.5-85.0) |
| openai | 49 (0/49) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 0.0% (0/49; 0.0-7.3) | -; flagged 100.0% (49/49; 92.7-100.0) | -; flagged 100.0% (49/49; 92.7-100.0) |
| openai-agents | 217 (0/217) | -; flagged 0.0% (0/217; 0.0-1.7) | -; flagged 0.0% (0/217; 0.0-1.7) | -; flagged 0.0% (0/217; 0.0-1.7) | -; flagged 0.0% (0/217; 0.0-1.7) | -; flagged 100.0% (217/217; 98.3-100.0) |
| pandas | 142 (0/142) | -; flagged 0.0% (0/142; 0.0-2.6) | -; flagged 0.0% (0/142; 0.0-2.6) | -; flagged 0.0% (0/142; 0.0-2.6) | -; flagged 100.0% (142/142; 97.4-100.0) | -; flagged 100.0% (142/142; 97.4-100.0) |
| pillow | 77 (0/77) | -; flagged 0.0% (0/77; 0.0-4.8) | -; flagged 0.0% (0/77; 0.0-4.8) | -; flagged 0.0% (0/77; 0.0-4.8) | -; flagged 100.0% (77/77; 95.2-100.0) | -; flagged 100.0% (77/77; 95.2-100.0) |
| pinecone | 58 (0/58) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 0.0% (0/58; 0.0-6.2) | -; flagged 100.0% (58/58; 93.8-100.0) | -; flagged 100.0% (58/58; 93.8-100.0) |
| polars | 148 (1/147) | 100.0% (1/1; 20.7-100.0); flagged 0.0% (0/147; 0.0-2.5) | 100.0% (1/1; 20.7-100.0); flagged 0.0% (0/147; 0.0-2.5) | 0.0% (0/1; 0.0-79.3); flagged 0.0% (0/147; 0.0-2.5) | 100.0% (1/1; 20.7-100.0); flagged 66.7% (98/147; 58.7-73.8) | 100.0% (1/1; 20.7-100.0); flagged 66.7% (98/147; 58.7-73.8) |
| pydantic | 145 (0/145) | -; flagged 0.0% (0/145; 0.0-2.6) | -; flagged 0.0% (0/145; 0.0-2.6) | -; flagged 0.0% (0/145; 0.0-2.6) | -; flagged 0.0% (0/145; 0.0-2.6) | -; flagged 0.0% (0/145; 0.0-2.6) |
| pydantic-ai-slim | 146 (10/136) | 100.0% (10/10; 72.2-100.0); flagged 0.0% (0/136; 0.0-2.7) | 100.0% (10/10; 72.2-100.0); flagged 0.0% (0/136; 0.0-2.7) | 0.0% (0/10; 0.0-27.8); flagged 0.0% (0/136; 0.0-2.7) | 100.0% (10/10; 72.2-100.0); flagged 55.1% (75/136; 46.8-63.3) | 100.0% (10/10; 72.2-100.0); flagged 55.1% (75/136; 46.8-63.3) |
| pydantic-settings | 20 (0/20) | -; flagged 0.0% (0/20; 0.0-16.1) | -; flagged 0.0% (0/20; 0.0-16.1) | -; flagged 0.0% (0/20; 0.0-16.1) | -; flagged 0.0% (0/20; 0.0-16.1) | -; flagged 0.0% (0/20; 0.0-16.1) |
| pymongo | 48 (0/48) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) |
| pypdf | 161 (0/161) | -; flagged 0.0% (0/161; 0.0-2.3) | -; flagged 0.0% (0/161; 0.0-2.3) | -; flagged 0.0% (0/161; 0.0-2.3) | -; flagged 100.0% (161/161; 97.7-100.0) | -; flagged 100.0% (161/161; 97.7-100.0) |
| pytest | 126 (0/126) | -; flagged 0.0% (0/126; 0.0-3.0) | -; flagged 0.0% (0/126; 0.0-3.0) | -; flagged 0.0% (0/126; 0.0-3.0) | -; flagged 92.9% (117/126; 87.0-96.2) | -; flagged 92.9% (117/126; 87.0-96.2) |
| python-dateutil | 22 (0/22) | -; flagged 0.0% (0/22; 0.0-14.9) | -; flagged 0.0% (0/22; 0.0-14.9) | -; flagged 0.0% (0/22; 0.0-14.9) | -; flagged 100.0% (22/22; 85.1-100.0) | -; flagged 100.0% (22/22; 85.1-100.0) |
| qdrant-client | 253 (5/248) | 100.0% (5/5; 56.6-100.0); flagged 0.0% (0/248; 0.0-1.5) | 100.0% (5/5; 56.6-100.0); flagged 0.0% (0/248; 0.0-1.5) | 0.0% (0/5; 0.0-43.4); flagged 0.0% (0/248; 0.0-1.5) | 0.0% (0/5; 0.0-43.4); flagged 0.0% (0/248; 0.0-1.5) | 0.0% (0/5; 0.0-43.4); flagged 0.0% (0/248; 0.0-1.5) |
| redis | 115 (0/115) | -; flagged 0.0% (0/115; 0.0-3.2) | -; flagged 0.0% (0/115; 0.0-3.2) | -; flagged 0.0% (0/115; 0.0-3.2) | -; flagged 54.8% (63/115; 45.7-63.6) | -; flagged 54.8% (63/115; 45.7-63.6) |
| scikit-learn | 164 (0/164) | -; flagged 0.0% (0/164; 0.0-2.3) | -; flagged 0.0% (0/164; 0.0-2.3) | -; flagged 0.0% (0/164; 0.0-2.3) | -; flagged 0.0% (0/164; 0.0-2.3) | -; flagged 0.0% (0/164; 0.0-2.3) |
| selenium | 308 (0/308) | -; flagged 0.0% (0/308; 0.0-1.2) | -; flagged 0.0% (0/308; 0.0-1.2) | -; flagged 0.0% (0/308; 0.0-1.2) | -; flagged 0.0% (0/308; 0.0-1.2) | -; flagged 0.0% (0/308; 0.0-1.2) |
| sqlalchemy | 305 (0/305) | -; flagged 0.0% (0/305; 0.0-1.2) | -; flagged 0.0% (0/305; 0.0-1.2) | -; flagged 0.0% (0/305; 0.0-1.2) | -; flagged 0.0% (0/305; 0.0-1.2) | -; flagged 0.0% (0/305; 0.0-1.2) |
| sqlmodel | 212 (0/212) | -; flagged 0.0% (0/212; 0.0-1.8) | -; flagged 0.0% (0/212; 0.0-1.8) | -; flagged 0.0% (0/212; 0.0-1.8) | -; flagged 0.0% (0/212; 0.0-1.8) | -; flagged 0.0% (0/212; 0.0-1.8) |
| starlette | 165 (0/165) | -; flagged 0.0% (0/165; 0.0-2.3) | -; flagged 0.0% (0/165; 0.0-2.3) | -; flagged 0.0% (0/165; 0.0-2.3) | -; flagged 51.5% (85/165; 43.9-59.0) | -; flagged 51.5% (85/165; 43.9-59.0) |
| streamlit | 269 (0/269) | -; flagged 0.0% (0/269; 0.0-1.4) | -; flagged 0.0% (0/269; 0.0-1.4) | -; flagged 0.0% (0/269; 0.0-1.4) | -; flagged 0.0% (0/269; 0.0-1.4) | -; flagged 0.0% (0/269; 0.0-1.4) |
| transformers | 155 (4/151) | 100.0% (4/4; 51.0-100.0); flagged 0.0% (0/151; 0.0-2.5) | 100.0% (4/4; 51.0-100.0); flagged 0.0% (0/151; 0.0-2.5) | 0.0% (0/4; 0.0-49.0); flagged 0.0% (0/151; 0.0-2.5) | 100.0% (4/4; 51.0-100.0); flagged 100.0% (151/151; 97.5-100.0) | 100.0% (4/4; 51.0-100.0); flagged 100.0% (151/151; 97.5-100.0) |
| typer | 69 (0/69) | -; flagged 0.0% (0/69; 0.0-5.3) | -; flagged 0.0% (0/69; 0.0-5.3) | -; flagged 0.0% (0/69; 0.0-5.3) | -; flagged 0.0% (0/69; 0.0-5.3) | -; flagged 100.0% (69/69; 94.7-100.0) |
| uvicorn | 48 (0/48) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 0.0% (0/48; 0.0-7.4) | -; flagged 100.0% (48/48; 92.6-100.0) |
| weaviate-client | 137 (0/137) | -; flagged 1.5% (2/137; 0.4-5.2) | -; flagged 1.5% (2/137; 0.4-5.2) | -; flagged 0.0% (0/137; 0.0-2.7) | -; flagged 10.9% (15/137; 6.7-17.3) | -; flagged 10.9% (15/137; 6.7-17.3) |
| werkzeug | 45 (0/45) | -; flagged 0.0% (0/45; 0.0-7.9) | -; flagged 0.0% (0/45; 0.0-7.9) | -; flagged 0.0% (0/45; 0.0-7.9) | -; flagged 31.1% (14/45; 19.5-45.7) | -; flagged 31.1% (14/45; 19.5-45.7) |
