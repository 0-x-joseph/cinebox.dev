"""Small offline catalogue of real TMDB titles; no API key/network needed to seed."""

# id, type, title, release date, genres, score, poster path, overview
TITLES = (
    (
        27205,
        "movie",
        "Inception",
        "2010-07-16",
        [(28, "Action"), (878, "Science Fiction")],
        8.4,
        "oYuLEt3zVCKq57qu2F8dT7NIa6f.jpg",
        "A team enters dreams to plant an idea instead of stealing one.",
    ),
    (
        157336,
        "movie",
        "Interstellar",
        "2014-11-05",
        [(12, "Adventure"), (878, "Science Fiction")],
        8.5,
        "gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
        "Explorers travel beyond the solar system in search of a future for humanity.",
    ),
    (
        550,
        "movie",
        "Fight Club",
        "1999-10-15",
        [(18, "Drama")],
        8.4,
        "pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg",
        "An office worker and a soap maker start an underground fight club.",
    ),
    (
        680,
        "movie",
        "Pulp Fiction",
        "1994-09-10",
        [(80, "Crime"), (18, "Drama")],
        8.5,
        "d5iIlFn5s0ImszYzBPb8JPIfbXD.jpg",
        "Intertwined stories of crime, chance, and redemption in Los Angeles.",
    ),
    (
        603,
        "movie",
        "The Matrix",
        "1999-03-31",
        [(28, "Action"), (878, "Science Fiction")],
        8.2,
        "f89U3ADr1oiB1s9GkdPOEpXUk5H.jpg",
        "A programmer discovers that his reality is a simulation.",
    ),
    (
        129,
        "movie",
        "Spirited Away",
        "2001-07-20",
        [(16, "Animation"), (14, "Fantasy")],
        8.5,
        "39wmItIWsg5sZMyRUHLkWBcuVCM.jpg",
        "A young girl finds courage while working in a mysterious spirit bathhouse.",
    ),
    (
        120,
        "movie",
        "The Lord of the Rings: The Fellowship of the Ring",
        "2001-12-18",
        [(12, "Adventure"), (14, "Fantasy")],
        8.4,
        "6oom5QYQ2yQTMJIbnvbkBL9cHo6.jpg",
        "A fellowship sets out to destroy a ring that could bring darkness "
        "to Middle-earth.",
    ),
    (
        414906,
        "movie",
        "The Batman",
        "2022-03-01",
        [(80, "Crime"), (9648, "Mystery")],
        7.7,
        "74xTEgt7R36Fpooo50r9T25onhq.jpg",
        "Gotham's vigilante follows a trail of clues left by a serial killer.",
    ),
    (
        496243,
        "movie",
        "Parasite",
        "2019-05-30",
        [(18, "Drama"), (53, "Thriller")],
        8.5,
        "7IiTTgloJzvGI1TAYymCfbfl3vT.jpg",
        "Two families become entangled in a story of class and ambition.",
    ),
    (
        329865,
        "movie",
        "Arrival",
        "2016-11-10",
        [(18, "Drama"), (878, "Science Fiction")],
        7.6,
        "x2FJsf1ElAgr63Y3PNPtJrcmpoe.jpg",
        "A linguist tries to understand visitors whose language changes "
        "how she sees time.",
    ),
    (
        693134,
        "movie",
        "Dune: Part Two",
        "2024-02-27",
        [(12, "Adventure"), (878, "Science Fiction")],
        8.2,
        "1pdfLvkbY9ohJlCjQH2CZjjYVvJ.jpg",
        "Paul Atreides joins the Fremen as conflict over Arrakis intensifies.",
    ),
    (
        105,
        "movie",
        "Back to the Future",
        "1985-07-03",
        [(12, "Adventure"), (35, "Comedy")],
        8.3,
        "fNOH9f1aA7XRTzl1sAOx9iF553Q.jpg",
        "A teenager travels to the past and must make sure his parents fall in love.",
    ),
    (
        1396,
        "tv",
        "Breaking Bad",
        "2008-01-20",
        [(18, "Drama"), (80, "Crime")],
        8.9,
        "3xnWaLQjelJDDF7LT1WBo6f4BRe.jpg",
        "A chemistry teacher's criminal enterprise changes his family and his life.",
    ),
    (
        70523,
        "tv",
        "Dark",
        "2017-12-01",
        [(18, "Drama"), (9648, "Mystery")],
        8.4,
        "apbrbWs8M9lyOpJYU5WXrpFbk1Z.jpg",
        "A disappearance exposes generations of secrets in a German town.",
    ),
    (
        95396,
        "tv",
        "Severance",
        "2022-02-18",
        [(18, "Drama"), (9648, "Mystery")],
        8.4,
        "pPHpeI2X1qEd1CS1SeyrdhZ4qnT.jpg",
        "Office workers have their memories divided between work and personal lives.",
    ),
    (
        76331,
        "tv",
        "Succession",
        "2018-06-03",
        [(18, "Drama")],
        8.3,
        "7HW47XbkNQ5fiwQFYGWdw9gs144.jpg",
        "A media dynasty wrestles with loyalty and the question of who will take over.",
    ),
)

PERSONAS = (
    (
        "maya",
        "Maya Chen",
        "Character-driven stories, late-night screenings, and a very long watchlist.",
    ),
    (
        "omar",
        "Omar Idrissi",
        "Sci-fi weekends. Always up for a good time-travel discussion.",
    ),
    (
        "lina",
        "Lina Haddad",
        "Animation, beautiful soundtracks, and films that stay with you.",
    ),
    (
        "noah",
        "Noah Brooks",
        "Rewatching the classics and finding something new every time.",
    ),
    ("ines", "Ines Amrani", "Mysteries and slow-burn thrillers. No spoilers, please."),
    ("leo", "Leo Martin", "Collecting comfort movies for rainy evenings."),
    (
        "sara",
        "Sara Benali",
        "Small details, strong performances, and thoughtful endings.",
    ),
    ("eli", "Eli Park", "One episode became a whole season again."),
    (
        "nora",
        "Nora Aziz",
        "Here for the cinematography and the conversations afterwards.",
    ),
    (
        "adam",
        "Adam Silva",
        "Making my way through everyone's must-watch recommendations.",
    ),
    ("yara", "Yara Mansour", "Fantasy worlds and stories with a little wonder."),
    (
        "sam",
        "Sam Rivera",
        "Movie nights are better when nobody agrees on the favourite.",
    ),
)

DISCUSSIONS = (
    (
        "The detail I noticed on a rewatch",
        "I paid much more attention to the background this time. "
        "The visual storytelling does a lot of work before anyone says a word. "
        "What did you pick up on?",
    ),
    (
        "Would you recommend this as a first watch?",
        "Putting together a weekend watchlist for a friend. "
        "Does this need a little context first, or is going in completely blind "
        "the best approach?",
    ),
    (
        "The soundtrack deserves its own discussion",
        "The music changes the mood of several scenes without drawing attention "
        "to itself. I have been listening to it all week.",
    ),
    (
        "A good pick for our next movie night?",
        "Looking for something that gives us plenty to talk about afterwards. "
        "This seems like a strong candidate; curious how it landed for everyone else.",
    ),
    (
        "What would you watch after this?",
        "I liked the atmosphere more than anything else. "
        "Looking for another film or show with a similar feeling, "
        "rather than exactly the same plot.",
    ),
    (
        "The performances really hold this together",
        "Even in the quieter scenes there is a lot happening. "
        "The supporting cast deserves more credit than it usually gets.",
    ),
)

REPLIES = (
    "Going in blind worked for me. I would save the analysis for afterwards.",
    "Agreed about the atmosphere. It stayed with me longer than I expected.",
    "This is on my weekend list now. Thanks for the recommendation!",
    "The quieter scenes were my favourite too; they make the big moments count.",
    "I had a different reaction the second time. Definitely worth revisiting.",
    "A movie-night pick for sure. Leave some time for the discussion afterwards.",
)
