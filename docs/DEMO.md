# Demo walkthrough (about 5 minutes)

Start both servers (see README). Everything below uses the real pipeline.

1. **Dashboard.** Note the sidebar badge "Extractive mode · no LLM". Click **Load sample stack** (or skip to step 2 with your own paper).
2. **Documents.** Drop `samples/object_detection_survey.pdf`. Watch the status go from uploaded to processed. Open the document: summary, keywords, entities, generated cards, text preview.
3. **Workspace.** Open the "YOLO" card. Show type, source quote with page, links with evidence. Click the source chip: the passage opens with the quote highlighted. Edit a card, open History, restore a version.
4. **Graph.** Dashed edges are suggestions. Click one, read the evidence, approve or reject. Drag between two cards to create a link. Filter by type.
5. **Assistant.** Ask "How are SLAM and path planning related?" (needs the sample stack), then "Compare A* and RRT*", then something unrelated. Click citation numbers. The last answer says nothing was found.
6. **Action Studio.** Choose *Calculate metrics*, select the two finding cards ("YOLO runs at 45 fps…", "…Faster R-CNN achieves a mAP of…"), request, read the approval dialog, approve. The statistics come from the numbers in the PDF. Then try *Python experiment template* and download it.
7. **History.** Activity log, execution history, and the contradiction candidate between the published A* result and the lab notes (sample stack).

Automated versions: `python scripts/e2e_demo.py` and `npm run test:e2e` (in `frontend`).
