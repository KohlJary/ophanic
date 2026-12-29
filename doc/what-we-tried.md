# We Tried to Kill It Twenty-One Times

Ophanic started as one idea: models think better when they draw the layout first. On December 28, 2026 we spent a day trying to prove it, and it wouldn't be proved. What we got was better: a tool that lets a model see its own page, stop rebuilding components you already have, and follow a delete through your database.

This is the whole list, misses included. We wrote each bet down before running it, with the result that would prove us wrong. Of twenty-one bets, two came true, and one of those was a bet that our own map *wouldn't* win. Four were flat misses. Six came out partial or unclear. The other nine couldn't tell us anything, mostly because the model was already close to perfect without help. (Two more came in after we'd picked the title. We bet against ourselves on both, and we were right on both.)

## What's left standing

**It sees what it built.** `ophanic see` renders the page and gives the model a map of it in text. On a page our own checklist scored 100 out of 100, it found "No conversations" sitting under three conversations. On another, it found a photo gallery squeezed to 23% of a phone screen where the drawing said 90%. Those are two finds from three pages we picked, so we can't give you a rate.

**It knows what you already have.** Over a ten-ticket build in a real codebase, Haiku 5.5 with the hooks on left about a third fewer duplicate components (3.8 against 5.7 per run) at 58% of the cost. That's three runs a side, and it missed our own bar, which was 40% fewer.

**It knows what's wired to what.** `ophanic atlas` maps a 441-file app in about five seconds with no model involved, and its table map matched all 98 foreign keys in the real database. Checking that map is how we found that deleting a file could delete its chat and leave the chat's message behind, pointing at nothing. On eight database tickets the model was already right 99.7% of the time without it. With it, the work cost 37% less. We hadn't bet on cost, so treat that as a lead until we do. We think there's more here. All our tests used an app the model could already search its way through, and the place a map should matter is a system too big or too old for that.

**It changes a drawing by saying what moved.** `ophanic edit` takes `move People left of Inbox` and redraws. Going back and forth in boxes and then building once cost **44% less** than building the page and changing it eight times. It was ahead by the second change, and you get a picture to argue over the whole way. The clock was a tie (more on that below).

**You get the picture, the model gets the words.** `ophanic tell` turns the settled drawing into written instructions, with no model involved. We took twelve finished layouts and built each one twice from the drawing and twice from the instructions. The drawing's pages followed the layout 92.7% of the time and the instructions' pages 99.7%, for 20% less. Some of that gap was our own bug: on four of the twelve, the drawing ran out of room and wrapped a row of four, and the builder copied it. The words still won on the other eight.

## What died

### Drawing first makes the model build better

This was the founding idea, so we gave it every chance we could think of.

| Who built it | The job | Ticket only | Written plan | Drawing |
|---|---|---|---|---|
| Haiku 5.5 | specs with every detail | 97.3 | | 95.2 |
| Haiku 5.5 | messy real-world tickets | 97.3 | 96.2 | 99.2 |
| Haiku 5.5 | odd shapes (radial menus, game boards) | 98.2 | 97.7 | 98.9 |
| Haiku 5.5 | changing big existing pages | 94.9 | | 96.5 |
| Haiku 5.5 | a real legacy app (phpBB) | 100 | | 96.4 |
| Haiku 4.5 | messy tickets | 95.5 | 95.5 | 93.1 |
| Haiku 4.5 | odd shapes | 81.0 | 88.6 | 92.9 |
| Haiku 4.5, thinking off | messy tickets | 93.5 | 96.2 | 93.0 |
| Haiku 4.5, thinking off | odd shapes | 73.5 | 82.9 | 81.8 |
| qwen3-coder | messy tickets | 85.0 | 81.7 | 80.9 |
| qwen3-coder | odd shapes | 69.0 | 83.1 | 71.2 |
| qwen3-14b | messy tickets | 75.6 | 83.7 | 78.5 |
| qwen3-14b | odd shapes | 61.4 | 66.1 | 61.6 |

<sub>Percent of layout checks passed, scored by script. Two or three builds per layout per column. On the two jobs that changed existing pages, the drawing was a map of what was already there.</sub>

The new Haiku doesn't need our help. The older one did get something from it. On odd shapes, drawing first took Haiku 4.5 from 81 to 93, and with its thinking off, from 74 to 82. Building from the *new* Haiku's drawings, it went from 74 to 89, better on seven of eight layouts and tied on the other. That last one is the strongest result drawing got all day.

The catch is that a written plan helped too. It got Haiku 4.5 most of the way there in one run and slightly further in the other, so we can say planning helped and can't say the boxes were what did it. The small local models did better with words in most cases.

We also checked whether a drawing is a good way to hand work from a strong model to a weaker one. It depended on who caught it: Haiku 4.5 did 7 points better from the drawing than from the written plan, and qwen3-coder did 3 points worse.

#### So is Haiku 5.5 already doing this in its head?

Maybe! We can't fucking see it, so who knows?!

It fits. The older model got better when it planned the layout first, the new one gets there without being asked, and it did hidden thinking on 41 of the 48 builds we checked. Something is happening in there. It could be sketching little boxes. The three summaries we got to read were words and sums, but a summary isn't the thinking. And the seven builds where it didn't think at all all scored 100, so it can also do it cold, at least on some layouts.

If you work somewhere that can read the raw thinking, please go look and tell us. We'd love to know if it's drawing.

**What we learned:** the models may have outgrown the crutch, or swallowed it. What they still can't do is look at the result. So the pitch flipped, from "draw before you build" to "look at what you built."

### A drawing makes a good memory

It doesn't. We tried four ways.

- **Keeping state in a drawing.** Over a 40-turn triage where the file was the model's only memory, plain notes scored 99.4 and a map 81.9. A box can only sit in one place, and real things belong to two: under a parent task *and* in a project.
- **Tracking a room full of people.** We made up a club of 30 people with forty nights of who likes whom. A map and a set of notes both answered 9 of 9. The map cost about three times as much.
- **Asking a big store.** With 887 real commits written as a list, a sorted list and a grid, Haiku 5.5 got 32, 31 and 30 of 32. Haiku 4.5 with its thinking off got 17, 19 and 14. The odd part is that the grid was its *best* form for vague half-memories (14 of 16, against 9 and 10) and got zero of 16 on questions about weeks and order, which is what a grid is supposed to be for.
- **Making an index.** Haiku 5.5 sorted 869 memories into 30 places, as a table of contents or as a map. A fresh model using only the index found the right place 79% of the time from the list and 68% from the map.

**What we learned:** keep memory as a plain list, sorted by topic. And change it a line at a time, because that was the one bet that won outright. Fed one night of the club at a time, Haiku 4.5 with thinking off either rewrote its whole notes file or only said what changed and let code file it:

| Night | 1 | 5 | 10 | 20 | 30 | 40 |
|---|---|---|---|---|---|---|
| Rewrites its notes | 93 | 96 | 88 | 83 | 81 | **75** |
| Says what changed | 63 | 90 | 91 | 93 | 95 | **96** |

Rewriting is a photocopy of a photocopy. Haiku 5.5 didn't have the problem: at night forty it scored 100 rewriting and 98 with commands, and the commands cost about a third as much. It's the same trick as `ophanic edit`, which is where the idea came from.

### Painting the answer on a map

We gave Haiku 5.5 platformer levels and asked it which coins you'd lose if a platform vanished, and where to add one so you could reach the goal. In a first try, letting code work out the jumps and painting them on a text map cut its work by more than half. So we ran it again on eight new levels, against a plain list of the same spots.

| What Haiku got | Right | Tokens it wrote |
|---|---|---|
| The level as numbers | 16 of 16 | 33,419 |
| ...and the reachable spots as a list | 16 of 16 | **10,149** |
| ...and the reachable spots painted on a map | 16 of 16 | 15,474 |

**What we learned:** the answers did the work, and the picture didn't. Let code figure out the hard part, then hand it over in plain words. That's a note to ourselves about the atlas, too: the drawing may be for you, and the list for the model.

### Settling it in boxes first is faster

It's a lot cheaper: 44%. It isn't faster. We gave Haiku 5.5 three screens and the same eight casual change requests ("no, put the reply box back under the messages"), four times each way.

| | Total time | Total cost | Layout score |
|---|---|---|---|
| Change the boxes, build once | 59 s | **$0.010** | 88 |
| Build the page, then edit it | 54 s | $0.017 | 95 |
| Save up all eight, build once | **25 s** | **$0.004** | 96 |

<sub>Three of our checks turned out to punish fair answers. Without them the scores are 93, 98 and 97.</sub>

Boxes were ahead on money by the second change. They lost points in two places. Some requests were drawn wrong, like a banner above the top bar when we'd asked for under it. You'd catch those by looking at the drawing, and nobody was looking. And some builds wrapped a row of four boxes into two rows. We blamed the model for that one until we looked at our own drawing, which had run out of room and wrapped the row first. That's why there's an `ophanic tell` now.

**What we learned:** if you already know what you want, say it all at once. Boxes are for when you don't, and need something to point at. The run also showed `edit` refusing 27 commands, mostly for saying "Cards row" when the box was called Cards. It takes that now.

### Three senses in one room

We built pretend rooms and gave Haiku 5.5 what three sensors saw, as three grids of numbers: how far, how warm, how bright. It had to find the people, the animals and the hot things, with coat racks and cardboard cutouts in the way.

| What did the looking | Score | Cost per room |
|---|---|---|
| Haiku, three grids | 87.8 | $0.0103 |
| Haiku, grids plus close-ups where code pointed | 88.0 | $0.0218 |
| Haiku, a plain list of what code found | 85.5 | $0.0029 |
| About forty lines of rules, no model | **89.2** | **free** |

We'd bet the grids would beat the list by 8 points, and they beat it by 2.3. Then Kohl asked, "Wait shouldn't the code be eliminating LLM calls?"

**What we learned:** try it with no model first. We built those rooms and wrote the rules, so the rules had it easy, and nothing in the rooms was small enough to need a close-up. A fair test needs mess, and details you can only see by leaning in.

### Our first plugin made things worse

The first version of the reuse hooks was supposed to cut duplicate components. Over ten tickets it left *more* of them than no plugin at all (3.5 against 2.8 per run) and cost 38% more. It only woke up when a ticket used a UI word, and none of the ten real tickets did. When it was over its size limit, it dropped the very components the ticket needed.

**What we learned:** real tickets don't say "component." We rebuilt the trigger and ranked the list by what the ticket is about, then ran ten new tickets. That's the "third fewer" above.

## A reader built for this

Everything else here was read by models raised on sentences. To them a grid is one very long line, and "the cell above" is a hundred characters back. So Kohl asked what happens if the model is built for it.

We trained toy readers from scratch on messy rooms, nested pages and floor plans. Same size, same drawings, same training. The only difference was how each knew where a character was: its place in one long line, or its row and column.

| | Share right |
|---|---|
| Guessing | 33 |
| Reads it as a line | 72 |
| Knows rows and columns | **95** |

On drawings of a width neither had trained on, the line reader slipped to 69 and the other stayed at 94. That's two tries each, and both tries agreed. People who work on [ARC's grid puzzles](https://arxiv.org/abs/2410.06405) have found that two directions help there too.

Then Kohl's other question: "would we want to train *all* our spatial arrangements into one fine tune, or like a bunch of atomic processors with an orchestrator?" One reader for all three kinds scored 95. Three specialists, each full size, scored 92. We gave them a week schedule, which none of them had seen. Starting from scratch got nowhere (50, a coin flip). Starting from the shared reader got 70, and starting from a specialist got 71, so we'd lost our bet that sharing wins there.

The useful part was how to add it. Retraining the whole shared reader on schedules dropped its old skills from 95 to 77. Freezing it and training a small add-on, 6% of its size, learned the schedule just as well, and the old reader is still there underneath.

**What we learned:** shared eyes, small add-ons. These are toys reading drawings our own code made, so it's a reason to try a bigger one, and nothing more yet. Nobody learned to spot a double-booking.

## How we got fooled

**We kept testing where there was nothing to win.** Eight of the bets told us nothing because the model was already nearly perfect without help. If the baseline is 97, you can't measure an improvement. Now we check the baseline first.

**We lost a whole run.** Forty-eight finished runs of the atlas test were in a temp folder when the machine went down. Before the crash the model had been using the map in 18 of 24 runs, and we'd seen no sign it made the work more complete. Runs get copied out as they finish now.

**We graded a right answer wrong.** In the memory store, some commits had been saved in two repos. The model named both and we marked it wrong until we read the misses. The club had a sentence of ours that could be read two ways, and the model read it the other way. Read the misses before you believe the score.

## What we haven't tested

- Whether `see` catches problems at a useful rate, against a screenshot or just asking the model to check its work.
- Whether a person who can see the boxes gets to "yeah, that" sooner, especially when they start out with no idea what they want.
- The table map's 37% saving, on new tickets, with the bet written first.
- Memory from real conversations, where nobody announces that anything changed.
- The toy reader above on real drawings, or at any size that matters.
- Any of this with a person in the loop. The drawing's best job is letting two people point at the same box, and we have no number for that.

The raw runs, with every prompt and output, are in our own receipts folder, which isn't public yet. Most of these are a few layouts, two or three runs each, mostly on one small model family. They're good enough to change our minds. They aren't good enough to change yours without a rerun, so [tell us](https://github.com/KohlJary/ophanic/issues) when yours comes out different.
