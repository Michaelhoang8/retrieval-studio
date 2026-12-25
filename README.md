# Where to cut the book

An AI that answers from your documents can only read so much at once. So the documents get cut into pieces, a search picks a few, and the AI reads those. Cut them badly and the answer never gets read.

![A question about Tesla, with strips of paper showing what gets read as the cuts get bigger](docs/images/scissors.webp)

**Try it:** download [`scissors/index.html`](scissors/index.html) and open it. It’s one file and works offline.

Pick a question, choose how big the pieces are and how much time there is to read, and see whether the answer makes it in. Behind it are 960 real questions, asked of 490 Wikipedia articles cut eight different ways.

| | 100 words to read | 400 words | 1,600 words |
| --- | --- | --- | --- |
| Cut by sentence | **73%** | 82% | 88% |
| Cut by paragraph | 64% | **84%** | **93%** |
| Whole articles | 2% | 9% | 29% |

There’s no best size. Small pieces win when there’s little time to read, and paragraphs win when there’s more.

## Find a passage

The other half is the search itself, over 20,963 Wikipedia paragraphs. Ask something and it finds the paragraph, shows why it picked that one, and gives you the source.

![A search for chlorophyll finds the Chloroplast article, with the matching words highlighted](docs/images/search.webp)

You only need Python 3.11:

```sh
python run.py --port 8906
```

Give it about 15 seconds to check its library, then open http://127.0.0.1:8906.

- **It learned from 20,294 pairs of right and wrong paragraphs.** On questions it never saw, it puts the right one first 75% of the time. Counting rare words alone gets 71%.
- **It shows its reasons.** Every score breaks down into what pushed it up or down.
- **It admits what it missed.** You can browse the questions it got wrong, including 43 where the right paragraph was never found.
- **Nothing is written by an AI.** You get the exact words from the article, and a citation you can save.

You can also [search your own text](docs/LEGACY.md) at `/legacy`.

<details>
<summary><b>Good to know</b></summary>

- “Found” means the answer was in the words that got read. It doesn’t mean an AI would then get it right.
- The search matches words, not meaning. It doesn’t know a car is an automobile.
- Each question was written about one paragraph, and only that one counts as right. Another might do just as well.
- Your question stays on your computer. Nothing is sent anywhere.
- More: [how it’s built](docs/ARCHITECTURE.md), [how it was trained and scored](docs/METHOD.md), [how to run it](docs/RUNBOOK.md), [where the text comes from](docs/PROVENANCE.md).

</details>

## Checking it

```sh
python -m unittest discover -s tests
node --test
python -m pip install -r requirements-study.txt
python -m unittest scissors.test_cut
python scripts/verify_independent.py
```

The search is written twice and both have to give the same ranking, once quickly and once by adding up every score the slow way. The training and all 960 rankings are also worked out again by a separate program.

Code: [MIT](LICENSE). Text and questions: Wikipedia and [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/), by Pranav Rajpurkar, Jian Zhang, Konstantin Lopyrev and Percy Liang, under CC BY-SA 4.0. Fonts are under the SIL Open Font License. [Details](docs/PROVENANCE.md).
