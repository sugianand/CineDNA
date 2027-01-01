import unittest
from datetime import date

from app.data.movies import MOVIES
from app.models import MovieDNA, SearchIntent
from app.services.ai import build_match_reason, parse_search_intent
from app.services.scoring import rank_movies, score_movie


class SearchIntentTests(unittest.TestCase):
    def test_explicit_reference_does_not_average_same_title_remakes(self):
        selected = MovieDNA(
            title="Echo", original_title="Écho", year=2000, country="USA",
            genres=["Drama"], themes=[], dimensions={"darkness": 20}, summary="Original.",
        )
        remake = selected.model_copy(update={
            "title": "The Echo Remake", "year": 2020, "dimensions": {"darkness": 80},
        })
        other = selected.model_copy(update={
            "title": "Quiet Journey", "original_title": None, "dimensions": {"darkness": 40},
        })
        catalog = [selected, remake, other]

        intent = parse_search_intent("movies like Echo", catalog, reference_movie=selected)
        self.assertEqual(intent.reference_titles, ["Echo"])
        self.assertEqual(intent.target_dimensions, {"darkness": 20})

        combined = parse_search_intent(
            "movies like Echo and Quiet Journey", catalog, reference_movie=selected,
        )
        self.assertEqual(combined.reference_titles, ["Echo", "Quiet Journey"])
        self.assertEqual(combined.target_dimensions, {"darkness": 30})

        named_remake = parse_search_intent(
            "movies like Echo and The Echo Remake", catalog, reference_movie=selected,
        )
        self.assertEqual(named_remake.reference_titles, ["Echo", "The Echo Remake"])
        self.assertEqual(named_remake.target_dimensions, {"darkness": 50})

    def test_compound_genre_matches_requested_theme(self):
        psychological_thriller = MovieDNA(
            title="Mind Game",
            year=2026,
            country="USA",
            genres=["Psychological Thriller"],
            themes=[],
            dimensions={},
            summary="A test psychological thriller.",
        )
        drama = MovieDNA(
            title="Quiet Day",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={},
            summary="A test drama.",
        )
        intent = SearchIntent(target_dimensions={}, include_themes=["thriller"])

        self.assertGreater(
            score_movie(psychological_thriller, intent),
            score_movie(drama, intent),
        )
        self.assertIn(
            "matches thriller",
            build_match_reason(psychological_thriller, intent),
        )

    def test_excluded_compound_genre_is_removed_from_ranking(self):
        intent = parse_search_intent("A dark mystery with no thriller", MOVIES)

        ranked = rank_movies(MOVIES, intent, limit=20)
        ranked_titles = {movie.title for movie, _score in ranked}

        self.assertNotIn("Shutter Island", ranked_titles)
        self.assertNotIn("Drishyam", ranked_titles)
        self.assertTrue(
            all(
                "thriller" not in " ".join(movie.genres).lower()
                for movie, _score in ranked
            )
        )

    def test_reference_movie_is_excluded_from_recommendations(self):
        intent = parse_search_intent("Like 3 Idiots", MOVIES)

        ranked = rank_movies(MOVIES, intent, limit=6)
        ranked_titles = [movie.title for movie, _score in ranked]

        self.assertEqual(intent.reference_titles, ["3 Idiots"])
        self.assertNotIn("3 Idiots", ranked_titles)
        self.assertEqual(len(ranked), 6)

    def test_reference_movie_exclusion_normalizes_titles(self):
        reference_movie = MovieDNA(
            title="Amelie!",
            original_title="Le Fabuleux Destin d'Amélie",
            year=2001,
            country="France",
            genres=["Romance"],
            themes=["love"],
            dimensions={"romance": 85},
            summary="The selected reference movie.",
        )
        alternative = MovieDNA(
            title="Before Sunrise",
            year=1995,
            country="USA",
            genres=["Romance"],
            themes=["love"],
            dimensions={"romance": 82},
            summary="A different romantic movie.",
        )

        for reference_title in ("Amélie", "Le Fabuleux Destin d’Amélie"):
            with self.subTest(reference_title=reference_title):
                intent = SearchIntent(
                    target_dimensions={"romance": 85},
                    reference_titles=[reference_title],
                )
                ranked = rank_movies([reference_movie, alternative], intent)

                self.assertEqual(
                    [movie.title for movie, _score in ranked],
                    ["Before Sunrise"],
                )

    def test_keywords_do_not_match_inside_unrelated_words(self):
        intent = parse_search_intent(
            "A breakfast story set in Indiana about satisfaction",
            MOVIES,
        )

        self.assertNotIn("pacing", intent.target_dimensions)
        self.assertNotIn("action", intent.target_dimensions)
        self.assertNotIn("action", intent.include_themes)
        self.assertEqual(intent.preferred_countries, [])

    def test_hyphenated_phrases_still_match(self):
        intent = parse_search_intent(
            "A fast-paced Indian science-fiction action movie",
            MOVIES,
        )

        self.assertEqual(intent.target_dimensions["pacing"], 85)
        self.assertEqual(intent.target_dimensions["action"], 75)
        self.assertIn("science fiction", intent.include_themes)
        self.assertIn("India", intent.preferred_countries)
        self.assertEqual(intent.excluded_countries, [])

    def test_negated_country_preferences_are_excluded(self):
        cases = (
            ("No Indian movies", "India"),
            ("Anything but Hollywood", "USA"),
            ("No Korean movies", "South Korea"),
            ("No anime", "Japan"),
        )

        for query, excluded_country in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertIn(excluded_country, intent.excluded_countries)
                self.assertNotIn(excluded_country, intent.preferred_countries)
                self.assertTrue(ranked)
                self.assertTrue(
                    all(
                        movie.country != excluded_country
                        for movie, _score in ranked
                    )
                )

    def test_non_prefix_excludes_country_and_theme_preferences(self):
        intent = parse_search_intent("a non-Indian, non-horror movie", MOVIES)

        ranked = rank_movies(MOVIES, intent, limit=20)

        self.assertEqual(intent.preferred_countries, [])
        self.assertEqual(intent.excluded_countries, ["India"])
        self.assertIn("horror", intent.exclude_themes)
        self.assertNotIn("horror", intent.include_themes)
        self.assertTrue(ranked)
        self.assertTrue(
            all(
                movie.country != "India" and "Horror" not in movie.genres
                for movie, _score in ranked
            )
        )

    def test_korean_preference_ranks_south_korean_movies_first(self):
        intent = parse_search_intent("a Korean thriller", MOVIES)
        ranked = rank_movies(MOVIES, intent, limit=3)

        self.assertEqual(intent.preferred_countries, ["South Korea"])
        self.assertIn("thriller", intent.include_themes)
        self.assertEqual(ranked[0][0].title, "Parasite")
        self.assertEqual(ranked[0][0].country, "South Korea")

    def test_japanese_aliases_rank_japanese_movies_first(self):
        for query in ("a Japanese movie", "anime"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=3)

                self.assertEqual(intent.preferred_countries, ["Japan"])
                self.assertEqual(ranked[0][0].title, "Spirited Away")
                self.assertEqual(ranked[0][0].country, "Japan")

    def test_expanded_country_aliases_use_new_offline_coverage(self):
        cases = (
            ("a French romantic comedy", "France", "Amélie"),
            ("a Brazilian crime drama", "Brazil", "City of God"),
        )

        for query, country, expected_title in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=6)

                self.assertEqual(intent.preferred_countries, [country])
                self.assertTrue(ranked)
                self.assertEqual(ranked[0][0].title, expected_title)
                self.assertTrue(
                    all(movie.country == country for movie, _score in ranked)
                )

    def test_tmdb_country_aliases_become_search_preferences(self):
        cases = (
            ("Argentine crime dramas", "Argentina"),
            ("Australian thrillers", "Australia"),
            ("Canadian mysteries", "Canada"),
            ("Chinese action movies", "China"),
            ("German dramas", "Germany"),
            ("Hong Kong cinema", "Hong Kong"),
            ("Irish comedies", "Ireland"),
            ("Italian comedies", "Italy"),
            ("Mexican films", "Mexico"),
            ("New Zealand adventures", "New Zealand"),
            ("Nollywood dramas", "Nigeria"),
            ("Norwegian mysteries", "Norway"),
            ("Polish dramas", "Poland"),
            ("South African thrillers", "South Africa"),
            ("Spanish movies", "Spain"),
            ("Swedish thrillers", "Sweden"),
            ("Danish crime movies", "Denmark"),
            ("Turkish dramas", "Turkey"),
            ("British crime movies", "United Kingdom"),
            ("US movies", "USA"),
            ("US films", "USA"),
            ("movies from the US", "USA"),
        )

        for query, country in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.preferred_countries, [country])

        excluded = parse_search_intent("no Canadian or Mexican movies", MOVIES)
        self.assertEqual(excluded.preferred_countries, [])
        self.assertEqual(excluded.excluded_countries, ["Canada", "Mexico"])

        excluded_us = parse_search_intent("no US films", MOVIES)
        self.assertEqual(excluded_us.preferred_countries, [])
        self.assertEqual(excluded_us.excluded_countries, ["USA"])

        excluded_the_us = parse_search_intent(
            "British movies but not the US",
            MOVIES,
        )
        self.assertEqual(excluded_the_us.preferred_countries, ["United Kingdom"])
        self.assertEqual(excluded_the_us.excluded_countries, ["USA"])

        for query in (
            "movies that make us laugh",
            "show us movies with plot twists",
            "give us films from the 2000s",
        ):
            with self.subTest(query=query):
                pronoun = parse_search_intent(query, MOVIES)
                self.assertEqual(pronoun.preferred_countries, [])

    def test_canonical_country_names_filter_results(self):
        for country in ("Brazil", "France", "India", "Japan", "South Korea", "USA"):
            with self.subTest(country=country):
                intent = parse_search_intent(f"movies from {country}", MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.preferred_countries, [country])
                self.assertTrue(ranked)
                self.assertTrue(
                    all(movie.country == country for movie, _score in ranked)
                )

    def test_not_from_country_excludes_that_country(self):
        intent = parse_search_intent("movies not from India", MOVIES)
        ranked = rank_movies(MOVIES, intent, limit=20)

        self.assertEqual(intent.preferred_countries, [])
        self.assertEqual(intent.excluded_countries, ["India"])
        self.assertTrue(ranked)
        self.assertTrue(
            all(movie.country != "India" for movie, _score in ranked)
        )

    def test_outside_country_phrases_exclude_matching_countries(self):
        for query in (
            "movies outside India and Japan",
            "movies outside of India and Japan",
            "movies from outside India and Japan",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.preferred_countries, [])
                self.assertEqual(intent.excluded_countries, ["India", "Japan"])
                self.assertTrue(ranked)
                self.assertTrue(
                    all(
                        movie.country not in {"India", "Japan"}
                        for movie, _score in ranked
                    )
                )

    def test_regional_indian_languages_are_recognized(self):
        for query in (
            "a Telugu action movie",
            "a Tamil thriller",
            "a Malayalam drama",
            "a Kannada adventure",
            "a Bengali mystery",
            "a Marathi comedy",
            "a Punjabi movie",
            "a Gujarati film",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.preferred_countries, ["India"])

    def test_preferred_country_limits_results_when_catalog_has_matches(self):
        intent = parse_search_intent("a Bengali mystery", MOVIES)
        ranked = rank_movies(MOVIES, intent, limit=20)

        self.assertTrue(ranked)
        self.assertTrue(
            all(movie.country == "India" for movie, _score in ranked)
        )

    def test_preferred_country_falls_back_when_catalog_has_no_matches(self):
        intent = SearchIntent(
            target_dimensions={},
            preferred_countries=["Iceland"],
        )

        ranked = rank_movies(MOVIES, intent, limit=3)

        self.assertEqual(len(ranked), 3)

    def test_supported_country_does_not_fall_back_after_other_filters(self):
        intent = parse_search_intent("Indian movies from the 1990s", MOVIES)

        ranked = rank_movies(MOVIES, intent, limit=6)

        self.assertEqual(ranked, [])

    def test_sci_fi_aliases_map_to_science_fiction(self):
        for query in ("A fast sci-fi movie", "A sci fi epic", "Something scifi"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=3)

                self.assertIn("science fiction", intent.include_themes)
                self.assertTrue(
                    all("Science Fiction" in movie.genres for movie, _score in ranked)
                )

    def test_fantasy_queries_rank_and_exclude_fantasy_movies(self):
        intent = parse_search_intent("a fantasy movie", MOVIES)
        ranked = rank_movies(MOVIES, intent, limit=2)

        self.assertIn("fantasy", intent.include_themes)
        self.assertTrue(
            all("Fantasy" in movie.genres for movie, _score in ranked)
        )

        excluded = parse_search_intent("anything but fantasy", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded, limit=20)

        self.assertIn("fantasy", excluded.exclude_themes)
        self.assertTrue(
            all("Fantasy" not in movie.genres for movie, _score in excluded_ranked)
        )

    def test_animation_aliases_rank_and_exclude_animated_movies(self):
        for query in ("an animated movie", "a cartoon", "cartoons"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=1)

                self.assertIn("animation", intent.include_themes)
                self.assertEqual(ranked[0][0].title, "Spirited Away")

        excluded = parse_search_intent("anything but animated", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded, limit=20)

        self.assertIn("animation", excluded.exclude_themes)
        self.assertTrue(
            all("Animation" not in movie.genres for movie, _score in excluded_ranked)
        )

    def test_catalog_genres_automatically_become_search_preferences(self):
        for genre in ("Adventure", "Crime", "Drama"):
            with self.subTest(genre=genre):
                intent = parse_search_intent(f"a {genre.lower()} movie", MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=1)

                self.assertIn(genre.lower(), intent.include_themes)
                self.assertIn(genre, ranked[0][0].genres)

        excluded = parse_search_intent("anything but adventure", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded, limit=20)

        self.assertIn("adventure", excluded.exclude_themes)
        self.assertTrue(
            all("Adventure" not in movie.genres for movie, _score in excluded_ranked)
        )

    def test_biography_aliases_rank_and_exclude_biographical_movies(self):
        for query in (
            "a biopic",
            "a biographical drama",
            "movies based on a true story",
            "films based on real events",
            "movies based on actual events",
            "films inspired by actual events",
            "movies based on real life",
            "real story movies",
            "real-life story movies",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=2)

                self.assertIn("biography", intent.include_themes)
                self.assertEqual(
                    {movie.title for movie, _score in ranked},
                    {"Oppenheimer", "Dangal"},
                )

        historical_biography = parse_search_intent(
            "a historical biography",
            MOVIES,
        )
        historical_biography_ranked = rank_movies(
            MOVIES,
            historical_biography,
            limit=1,
        )

        self.assertEqual(
            historical_biography.include_themes,
            ["biography", "history"],
        )
        self.assertEqual(
            historical_biography_ranked[0][0].title,
            "Oppenheimer",
        )

        excluded = parse_search_intent("no biopics", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded, limit=20)

        self.assertEqual(excluded.exclude_themes, ["biography"])
        self.assertTrue(
            all("Biography" not in movie.genres for movie, _score in excluded_ranked)
        )

        excluded_true_story = parse_search_intent(
            "not based on actual events",
            MOVIES,
        )
        excluded_true_story_ranked = rank_movies(
            MOVIES,
            excluded_true_story,
            limit=20,
        )

        self.assertEqual(excluded_true_story.exclude_themes, ["biography"])
        self.assertTrue(excluded_true_story_ranked)
        self.assertTrue(all(
            "Biography" not in movie.genres
            for movie, _score in excluded_true_story_ranked
        ))

    def test_superhero_aliases_rank_and_exclude_superhero_movies(self):
        superhero_titles = {
            "Avengers: Endgame",
            "Spider-Man: Into the Spider-Verse",
            "The Dark Knight",
        }

        for query in ("superhero movies", "super hero films", "comic book movies"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=3)

                self.assertEqual(intent.include_themes, ["superhero"])
                self.assertEqual(
                    {movie.title for movie, _score in ranked},
                    superhero_titles,
                )

        excluded = parse_search_intent("no superhero movies", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded, limit=20)

        self.assertEqual(excluded.include_themes, [])
        self.assertEqual(excluded.exclude_themes, ["superhero"])
        self.assertTrue(excluded_ranked)
        self.assertTrue(
            superhero_titles.isdisjoint(
                movie.title for movie, _score in excluded_ranked
            )
        )

    def test_catalog_themes_automatically_become_search_preferences(self):
        revenge_movie = MovieDNA(
            title="Settling the Score",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=["revenge"],
            dimensions={},
            summary="A revenge test movie.",
        )
        neutral_movie = MovieDNA(
            title="A Quiet Afternoon",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=["friendship"],
            dimensions={},
            summary="A friendship test movie.",
        )
        movies = [neutral_movie, revenge_movie]

        intent = parse_search_intent("a revenge movie", movies)
        ranked = rank_movies(movies, intent, limit=2)

        self.assertEqual(intent.include_themes, ["revenge"])
        self.assertEqual(ranked[0][0].title, "Settling the Score")

        excluded = parse_search_intent("no revenge movies", movies)
        excluded_ranked = rank_movies(movies, excluded, limit=2)

        self.assertEqual(excluded.include_themes, [])
        self.assertEqual(excluded.exclude_themes, ["revenge"])
        self.assertEqual(
            [movie.title for movie, _score in excluded_ranked],
            ["A Quiet Afternoon"],
        )

    def test_plural_catalog_themes_map_to_singular_preferences(self):
        memory_movie = MovieDNA(
            title="Remember This",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=["memory"],
            dimensions={},
            summary="A memory test movie.",
        )
        neutral_movie = MovieDNA(
            title="A Quiet Afternoon",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=["friendship"],
            dimensions={},
            summary="A friendship test movie.",
        )
        movies = [neutral_movie, memory_movie]

        intent = parse_search_intent("stories about memories", movies)
        ranked = rank_movies(movies, intent, limit=2)

        self.assertEqual(intent.include_themes, ["memory"])
        self.assertEqual(ranked[0][0].title, "Remember This")

        excluded = parse_search_intent("no memories", movies)
        excluded_ranked = rank_movies(movies, excluded, limit=2)

        self.assertEqual(excluded.include_themes, [])
        self.assertEqual(excluded.exclude_themes, ["memory"])
        self.assertEqual(
            [movie.title for movie, _score in excluded_ranked],
            ["A Quiet Afternoon"],
        )

    def test_tmdb_only_genre_aliases_become_search_preferences(self):
        cases = (
            ("a nature documentary", "documentary"),
            ("nonfiction movies", "documentary"),
            ("a historical film", "history"),
            ("a period piece", "history"),
            ("costume dramas", "history"),
            ("a musical", "music"),
            ("cowboy movies", "western"),
        )

        for query, genre in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertIn(genre, intent.include_themes)

        excluded = parse_search_intent("no documentaries or westerns", MOVIES)
        self.assertEqual(excluded.include_themes, [])
        self.assertEqual(excluded.exclude_themes, ["documentary", "western"])

        excluded_period = parse_search_intent("no period pieces", MOVIES)
        excluded_ranked = rank_movies(MOVIES, excluded_period, limit=20)
        self.assertEqual(excluded_period.include_themes, [])
        self.assertEqual(excluded_period.exclude_themes, ["history"])
        self.assertTrue(excluded_ranked)
        self.assertTrue(all(
            "History" not in movie.genres for movie, _score in excluded_ranked
        ))

    def test_family_audience_aliases_become_search_preferences(self):
        for query in (
            "kids movies",
            "kid-friendly films",
            "children's movies",
            "movies for kids",
            "something for children",
            "a child-friendly movie",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.include_themes, ["family friendly"])
                self.assertTrue(ranked)
                self.assertEqual(ranked[0][0].title, "Coco")
                self.assertTrue(all(
                    "Family" in movie.genres for movie, _score in ranked
                ))
                self.assertIn(
                    "matches family friendly",
                    build_match_reason(ranked[0][0], intent),
                )

        for query in ("no kids movies", "not for kids"):
            with self.subTest(query=query):
                excluded = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, excluded, limit=20)

                self.assertEqual(excluded.include_themes, [])
                self.assertEqual(excluded.exclude_themes, ["family friendly"])
                self.assertTrue(ranked)
                self.assertTrue(all(
                    "Family" not in movie.genres for movie, _score in ranked
                ))

    def test_release_periods_filter_ranked_movies(self):
        cases = (
            ("movies from the 1970s", 1970, 1979),
            ("movies from the 1960's", 1960, 1969),
            ("movies from the 1990s", 1990, 1999),
            ("movies from the 2000’s", 2000, 2009),
            ("movies from the 2010s", 2010, 2019),
            ("movies released in 2015", 2015, 2015),
            ("something from 2015", 2015, 2015),
            ("anything from the year 2015", 2015, 2015),
            ("one during 2015", 2015, 2015),
            ("something released back in 2015", 2015, 2015),
            ("something from back in 2015", 2015, 2015),
            ("movies released in the year 2015", 2015, 2015),
            ("movies made in 2015", 2015, 2015),
            ("movies made in year 2015", 2015, 2015),
            ("films produced in 2015", 2015, 2015),
            ("films produced in the year 2015", 2015, 2015),
            ("films produced back in 2015", 2015, 2015),
            ("movies during 2015", 2015, 2015),
            ("movies released during 2015", 2015, 2015),
            ("films made during the year 2015", 2015, 2015),
            ("movies that came out in 2015", 2015, 2015),
            ("films that came out during the year 2015", 2015, 2015),
            ("films that came out back in 2015", 2015, 2015),
            ("movies that came out 2015", 2015, 2015),
            ("movies from 2015", 2015, 2015),
            ("movies from the year 2015", 2015, 2015),
            ("films from 2015", 2015, 2015),
            ("film in 2015", 2015, 2015),
            ("movies of 2015", 2015, 2015),
            ("films of the year 2015", 2015, 2015),
            ("best movies of 2015", 2015, 2015),
            ("releases from 2015", 2015, 2015),
            ("best releases of 2015", 2015, 2015),
            ("titles from 2015", 2015, 2015),
            ("best titles of 2015", 2015, 2015),
            ("movies 2015", 2015, 2015),
            ("2015 films", 2015, 2015),
            ("a 2015 release", 2015, 2015),
            ("2015 releases", 2015, 2015),
            ("a 2015 title", 2015, 2015),
            ("2015 titles", 2015, 2015),
            ("movies released 2015", 2015, 2015),
            ("released 2015 movies", 2015, 2015),
            ("made in 2015 movies", 2015, 2015),
            ("produced 2015 films", 2015, 2015),
            ("movies from 2020 or 2021", 2020, 2021),
            ("movies released in both 2021 and 2020", 2020, 2021),
            ("2020 and 2021 films", 2020, 2021),
            ("movies between 2014 and 2018", 2014, 2018),
            ("movies between 2018 and 2014", 2014, 2018),
            ("movies between the year 2014 and the year 2018", 2014, 2018),
            ("movies from 2014 to 2018", 2014, 2018),
            ("movies from year 2014 to year 2018", 2014, 2018),
            ("movies from 2014 through 2018", 2014, 2018),
            ("films released from the year 2018 through the year 2014", 2014, 2018),
            ("movies from 2014 until 2018", 2014, 2018),
            ("films released 2014 until 2018", 2014, 2018),
            ("released 2018 until 2014 films", 2014, 2018),
            ("films released from 2018 to 2014", 2014, 2018),
            ("movies from 2014-2018", 2014, 2018),
            ("films from 2018–2014", 2014, 2018),
            ("movies between 2014—2018", 2014, 2018),
            ("movies from 2014-18", 2014, 2018),
            ("films released 2018-14", 2014, 2018),
            ("movies between 1998 and 02", 1998, 2002),
            ("movies 2014-2018", 2014, 2018),
            ("films released 2014 to 2018", 2014, 2018),
            ("2018–2014 movies", 2014, 2018),
            ("released 2014-2018 films", 2014, 2018),
            ("movies after 2018", 2019, None),
            ("movies after the year 2018", 2019, None),
            ("after 2018 movies", 2019, None),
            ("newer than 2018 movies", 2019, None),
            ("post-2010 movies", 2011, None),
            ("movies since 2019", 2019, None),
            ("movies since the year 2019", 2019, None),
            ("since 2019 movies", 2019, None),
            ("movies before 2010", None, 2009),
            ("movies before the year 2010", None, 2009),
            ("before 2010 movies", None, 2009),
            ("older than 2010 movies", None, 2009),
            ("pre-2010 movies", None, 2009),
            ("movies from 2015 onwards", 2015, None),
            ("movies from 2015 or later", 2015, None),
            ("2015 and newer films", 2015, None),
            ("movies from 2015 to present", 2015, None),
            ("movies from 2015-present", 2015, None),
            ("2015-present movies", 2015, None),
            ("movies from 2015 to date", 2015, None),
            ("movies from 2015-current", 2015, None),
            ("films released 2015 through today", 2015, None),
            ("movies between 2015 and now", 2015, None),
            ("movies between 2015 and current", 2015, None),
            ("movies between 2015 and the current year", 2015, None),
            ("movies between 2015 and this year", 2015, None),
            ("films from 2015 to this year", 2015, None),
            ("movies not before 2015", 2015, None),
            ("movies no earlier than the year 2015", 2015, None),
            ("movies not released before 2015", 2015, None),
            ("movies not made before 2015", 2015, None),
            ("movies no earlier than 2015", 2015, None),
            ("movies released on or after 2015", 2015, None),
            ("movies at least 2015", 2015, None),
            ("movies no older than 2015", 2015, None),
            ("movies not older than 2015", 2015, None),
            ("movies up to 2015", None, 2015),
            ("movies through 2015", None, 2015),
            ("movies until 2015", None, 2015),
            ("movies up to the year 2015", None, 2015),
            ("films released through the year 2015", None, 2015),
            ("films released until the year 2015", None, 2015),
            ("2015 or earlier movies", None, 2015),
            ("movies not after 2015", None, 2015),
            ("movies no later than the year 2015", None, 2015),
            ("movies not released after 2015", None, 2015),
            ("movies not made after 2015", None, 2015),
            ("movies no later than 2015", None, 2015),
            ("movies released on or before 2015", None, 2015),
            ("movies at most 2015", None, 2015),
            ("movies no newer than 2015", None, 2015),
            ("movies not newer than 2015", None, 2015),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(
                    all(
                        (min_year is None or movie.year >= min_year)
                        and (max_year is None or movie.year <= max_year)
                        for movie, _score in ranked
                    )
                )

    def test_relative_release_periods_follow_the_calendar_year(self):
        current_year = date.today().year
        current_decade_start = current_year // 10 * 10
        previous_decade_start = (current_year // 10 - 1) * 10
        cases = (
            ("movies from this year", current_year, current_year),
            ("films from the current year", current_year, current_year),
            ("movies from last year", current_year - 1, current_year - 1),
            ("films from the previous year", current_year - 1, current_year - 1),
            ("movies exactly 5 years old", current_year - 5, current_year - 5),
            ("films that are 5 years old", current_year - 5, current_year - 5),
            ("movies released 5 years ago", current_year - 5, current_year - 5),
            ("5-year-old movies", current_year - 5, current_year - 5),
            ("5 year old films", current_year - 5, current_year - 5),
            ("movies that came out 5 years ago", current_year - 5, current_year - 5),
            ("movies a year old", current_year - 1, current_year - 1),
            ("one-year-old films", current_year - 1, current_year - 1),
            ("movies from a year ago", current_year - 1, current_year - 1),
            ("films released one year ago", current_year - 1, current_year - 1),
            ("movies released a year back", current_year - 1, current_year - 1),
            ("films from five years back", current_year - 5, current_year - 5),
            ("movies that came out 2 years back", current_year - 2, current_year - 2),
            ("movies a couple years old", current_year - 2, current_year - 2),
            ("films released a couple of years ago", current_year - 2, current_year - 2),
            ("movies a few years old", current_year - 3, current_year - 3),
            ("films released a few years ago", current_year - 3, current_year - 3),
            ("movies half a dozen years old", current_year - 6, current_year - 6),
            ("films released a dozen years ago", current_year - 12, current_year - 12),
            ("movies 2 yrs old", current_year - 2, current_year - 2),
            ("films released 2 yrs ago", current_year - 2, current_year - 2),
            ("movies five years old", current_year - 5, current_year - 5),
            ("ten-year-old films", current_year - 10, current_year - 10),
            ("movies made twenty five years ago", current_year - 25, current_year - 25),
            ("movies ninety nine years old", current_year - 99, current_year - 99),
            ("movies from the past year", current_year, current_year),
            ("films in the most recent year", current_year, current_year),
            ("past year movies", current_year, current_year),
            ("movies this past year", current_year, current_year),
            ("films released this past year", current_year, current_year),
            ("movies made this past year", current_year, current_year),
            ("movies from the past 5 years", current_year - 4, current_year),
            ("movies from the last couple of years", current_year - 1, current_year),
            ("movies from the last few years", current_year - 2, current_year),
            ("movies from the last half dozen years", current_year - 5, current_year),
            ("movies from the last dozen years", current_year - 11, current_year),
            ("movies from the last 5 yrs", current_year - 4, current_year),
            ("movies from the latest 5 years", current_year - 4, current_year),
            ("films over the most recent five years", current_year - 4, current_year),
            ("movies in the last 10 years", current_year - 9, current_year),
            ("movies from the last decade", current_year - 9, current_year),
            ("movies between 2015 and last year", 2015, current_year - 1),
            ("films from 2015 to the previous year", 2015, current_year - 1),
            ("films in the past decade", current_year - 9, current_year),
            ("movies over the past decade", current_year - 9, current_year),
            ("movies from the past five years", current_year - 4, current_year),
            ("films in the last ten years", current_year - 9, current_year),
            ("movies over the past twenty five years", current_year - 24, current_year),
            ("movies within the last ninety nine years", current_year - 98, current_year),
            ("last five years movies", current_year - 4, current_year),
            ("latest five years movies", current_year - 4, current_year),
            ("past ten years films", current_year - 9, current_year),
            ("movies last five years", current_year - 4, current_year),
            ("movies most recent five years", current_year - 4, current_year),
            ("films past ten years", current_year - 9, current_year),
            ("last decade movies", current_year - 9, current_year),
            ("movies from the most recent decade", current_year - 9, current_year),
            ("movies from the previous five years", current_year - 5, current_year - 1),
            ("films in the prior ten years", current_year - 10, current_year - 1),
            ("previous five years movies", current_year - 5, current_year - 1),
            ("previous couple of years movies", current_year - 2, current_year - 1),
            ("previous few years movies", current_year - 3, current_year - 1),
            ("previous half a dozen years movies", current_year - 6, current_year - 1),
            ("previous dozen years movies", current_year - 12, current_year - 1),
            ("previous 2 yrs movies", current_year - 2, current_year - 1),
            ("movies previous five years", current_year - 5, current_year - 1),
            ("movies from the previous decade", previous_decade_start, previous_decade_start + 9),
            ("films in the prior decade", previous_decade_start, previous_decade_start + 9),
            ("previous decade movies", previous_decade_start, previous_decade_start + 9),
            ("movies previous decade", previous_decade_start, previous_decade_start + 9),
            ("movies from this decade", current_decade_start, current_year),
            ("films in the current decade", current_decade_start, current_year),
            ("this decade movies", current_decade_start, current_year),
            ("movies this decade", current_decade_start, current_year),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(
                    all(
                        min_year <= movie.year <= max_year
                        for movie, _score in ranked
                    )
                )

    def test_bare_recency_requests_filter_and_order_recent_releases(self):
        current_year = date.today().year
        catalog = [
            *MOVIES,
            next(movie for movie in MOVIES if movie.country == "India").model_copy(
                update={"title": "Recent Indian Fixture", "year": current_year - 1},
            ),
        ]

        for query in (
            "latest movies",
            "most recent films",
            "newest movies",
            "recent releases",
            "new releases",
            "recently released movies",
            "newly released films",
            "just released movies",
            "recently released Indian movies",
            "movies recently released",
            "movies released recently",
            "films released lately",
            "films which were released recently",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(catalog, intent, limit=20)
                years = [movie.year for movie, _score in ranked]

                self.assertTrue(intent.prefer_recent)
                self.assertEqual(intent.min_year, current_year - 4)
                self.assertEqual(intent.max_year, current_year)
                if "Indian" in query:
                    self.assertEqual(intent.preferred_countries, ["India"])
                    self.assertTrue(
                        all(movie.country == "India" for movie, _score in ranked)
                    )
                self.assertTrue(years)
                self.assertEqual(years, sorted(years, reverse=True))
                self.assertTrue(all(current_year - 4 <= year <= current_year for year in years))

    def test_numeric_title_prefix_is_not_a_reference_inside_a_release_window(self):
        intent = parse_search_intent("movies from 2001 onwards", MOVIES)
        self.assertEqual(intent.min_year, 2001)
        self.assertEqual(intent.reference_titles, [])
        comparison = parse_search_intent("like 2001 but darker", MOVIES)
        self.assertEqual(comparison.reference_titles, ["2001: A Space Odyssey"])

    def test_negated_recency_requests_exclude_the_recent_release_window(self):
        current_year = date.today().year

        for query in (
            "no recent movies",
            "not recently released films",
            "avoid new releases",
            "anything but the latest movies",
            "movies that are not recent",
            "movies that aren't recently released",
            "films which are not newly released",
            "no movies released recently",
            "movies that were not released recently",
            "films which weren't released lately",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)
                years = [movie.year for movie, _score in ranked]

                self.assertFalse(intent.prefer_recent)
                self.assertIsNone(intent.min_year)
                self.assertEqual(intent.max_year, current_year - 5)
                self.assertTrue(years)
                self.assertTrue(all(year <= current_year - 5 for year in years))

    def test_recency_requests_intersect_explicit_year_boundaries(self):
        current_year = date.today().year
        cases = (
            (
                f"recent movies after {current_year - 6}",
                current_year - 4,
                current_year,
                True,
            ),
            (
                f"latest films before {current_year}",
                current_year - 4,
                current_year - 1,
                True,
            ),
            (
                f"no recent movies after {current_year - 16}",
                current_year - 15,
                current_year - 5,
                False,
            ),
            (
                "avoid new releases from 2001 onwards",
                2001,
                current_year - 5,
                False,
            ),
        )

        for query, min_year, max_year, prefer_recent in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)
                years = [movie.year for movie, _score in ranked]

                self.assertEqual(intent.prefer_recent, prefer_recent)
                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(years)
                self.assertTrue(all(min_year <= year <= max_year for year in years))

    def test_relative_release_boundaries_follow_the_calendar_year(self):
        current_year = date.today().year
        cases = (
            ("movies before last year", None, current_year - 2),
            ("movies older than the previous year", None, current_year - 2),
            ("movies through last year", None, current_year - 1),
            ("movies at least 10 years old", None, current_year - 10),
            ("movies at least 10 yrs old", None, current_year - 10),
            ("movies at least a few years old", None, current_year - 3),
            ("movies at least half a dozen years old", None, current_year - 6),
            ("movies at least a dozen years old", None, current_year - 12),
            ("films at most 5 years old", current_year - 5, None),
            ("movies no more than 5 years old", current_year - 5, None),
            ("movies no older than 5 years", current_year - 5, None),
            ("movies up to 5 years old", current_year - 5, None),
            ("movies 5 years old or newer", current_year - 5, None),
            ("movies 10 years old or older", None, current_year - 10),
            ("movies younger than 5 years old", current_year - 4, None),
            ("movies younger than 5 yrs old", current_year - 4, None),
            ("movies younger than a few years old", current_year - 2, None),
            ("movies younger than half a dozen years old", current_year - 5, None),
            ("movies younger than a dozen years old", current_year - 11, None),
            ("films less than 5 years old", current_year - 4, None),
            ("movies under 5 years old", current_year - 4, None),
            ("movies newer than 5 years old", current_year - 4, None),
            ("movies older than 10 years old", None, current_year - 11),
            ("films more than 10 years old", None, current_year - 11),
            ("movies over 10 years old", None, current_year - 11),
            ("movies at most one year old", current_year - 1, None),
            ("movies older than one year old", None, current_year - 2),
            ("movies not older than 5 years old", current_year - 5, None),
            ("movies no newer than 5 years old", None, current_year - 5),
            ("movies not newer than 5 years old", None, current_year - 5),
            ("movies no younger than 5 years old", None, current_year - 5),
            ("movies not younger than 5 years old", None, current_year - 5),
            ("movies not more than 5 years old", current_year - 5, None),
            ("movies not less than 5 years old", None, current_year - 5),
            ("movies at most five years old", current_year - 5, None),
            ("movies older than ten years old", None, current_year - 11),
            ("movies not less than twenty five years old", None, current_year - 25),
            ("movies until the current year", None, current_year),
            ("movies after last year", current_year, None),
            ("movies newer than the previous year", current_year, None),
            ("movies since last year", current_year - 1, None),
            ("movies on or after the previous year", current_year - 1, None),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_inclusive_relative_year_boundaries_do_not_become_exact_years(self):
        current_year = date.today().year
        cases = (
            ("movies not before last year", current_year - 1, None),
            ("movies not produced before 2015", 2015, None),
            ("movies not produced before last year", current_year - 1, None),
            ("movies no earlier than last year", current_year - 1, None),
            ("movies at least the previous year", current_year - 1, None),
            ("movies from last year or later", current_year - 1, None),
            ("movies from last year onwards", current_year - 1, None),
            ("movies not after last year", None, current_year - 1),
            ("movies not produced after 2015", None, 2015),
            ("movies not produced after last year", None, current_year - 1),
            ("movies no later than last year", None, current_year - 1),
            ("movies at most the previous year", None, current_year - 1),
            ("last year or earlier movies", None, current_year - 1),
            ("last year and older movies", None, current_year - 1),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_compound_year_boundaries_preserve_both_limits(self):
        cases = (
            ("movies from 2010 or later but before 2019", 2010, 2018),
            ("movies from 2015 but before 2020", 2015, 2019),
            ("movies from the year 2015 but before 2020", 2015, 2019),
            ("films from 2015 and no later than 2020", 2015, 2020),
            ("movies after 2010 but 2019 or earlier", 2011, 2019),
            ("movies on or after 2010 and on or before 2018", 2010, 2018),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    min_year <= movie.year <= max_year
                    for movie, _score in ranked
                ))

    def test_explicit_year_ranges_honor_additional_boundaries(self):
        cases = (
            ("movies between 2000 and 2020 but after 2010", 2011, 2020),
            ("movies from 2000 to 2020 but before 2015", 2000, 2014),
            ("movies between 2000 and 2020 but no later than 2015", 2000, 2015),
            (
                "movies from 2000 to 2020, on or after 2010 and on or before 2018",
                2010,
                2018,
            ),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)

    def test_repeated_year_boundaries_use_the_strictest_limit(self):
        cases = (
            ("movies after 2000 but after 2010", 2011, None),
            ("movies since 2000 but since 2010", 2010, None),
            ("movies from 2000 or later but 2010 or later", 2010, None),
            ("movies before 2020 but before 2015", None, 2014),
            ("movies up to 2020 but up to 2015", None, 2015),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)

    def test_year_in_title_is_not_treated_as_release_filter(self):
        intent = parse_search_intent("Blade Runner 2049", MOVIES)

        self.assertIsNone(intent.min_year)
        self.assertIsNone(intent.max_year)

    def test_abbreviated_decades_are_normalized(self):
        for query, min_year, max_year in (
            ("movies from the 00s", 2000, 2009),
            ("movies from the '00s", 2000, 2009),
            ("movies from the 00's", 2000, 2009),
            ("movies from the 10s", 2010, 2019),
            ("movies from the noughties", 2000, 2009),
            ("movies from the aughts", 2000, 2009),
            ("movies from the 90s", 1990, 1999),
            ("movies from the '90s", 1990, 1999),
            ("movies from the 90's", 1990, 1999),
            ("nineties movies", 1990, 1999),
            ("eighties movies", 1980, 1989),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)

    def test_decade_segments_are_normalized(self):
        for query, min_year, max_year in (
            ("movies from the early 2000s", 2000, 2003),
            ("movies from the early 00s", 2000, 2003),
            ("movies from the early noughties", 2000, 2003),
            ("movies from the mid-2010s", 2014, 2016),
            ("movies from the late aughts", 2007, 2009),
            ("movies from the late 10s", 2017, 2019),
            ("movies from the late 2010's", 2017, 2019),
            ("films from the early '90s", 1990, 1993),
            ("late nineties movies", 1997, 1999),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)

    def test_decades_honor_additional_year_boundaries(self):
        for query, min_year, max_year in (
            ("movies from the 2000s but after 2004", 2005, 2009),
            ("movies from the 2000s before 2005", 2000, 2004),
            ("late noughties movies before 2009", 2007, 2008),
            ("90s movies from 1995 onwards", 1995, 1999),
            ("movies from the 2010s no later than 2015", 2010, 2015),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    min_year <= movie.year <= max_year
                    for movie, _score in ranked
                ))

    def test_decade_boundaries_apply_outside_the_named_decade(self):
        for query, min_year, max_year in (
            ("movies from before the 2000s", None, 1999),
            ("movies after the 90s", 2000, None),
            ("movies through the 90s", None, 1999),
            ("movies since the nineties", 1990, None),
            ("90s movies or later", 1990, None),
            ("90s movies or earlier", None, 1999),
            ("movies newer than the 2000s", 2010, None),
            ("movies older than the 2010s", None, 2009),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_centuries_filter_ranked_movies_and_honor_year_boundaries(self):
        for query, min_year, max_year in (
            ("20th century movies", 1901, 2000),
            ("movies from the twentieth century", 1901, 2000),
            ("21st-century films", 2001, 2100),
            ("twenty-first century movies", 2001, 2100),
            ("20th century movies after 1995", 1996, 2000),
            ("21st century movies through 2010", 2001, 2010),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    min_year <= movie.year <= max_year
                    for movie, _score in ranked
                ))

    def test_century_boundaries_apply_outside_the_named_century(self):
        for query, min_year, max_year in (
            ("movies after the 20th century", 2001, None),
            ("films before the twenty-first century", None, 2000),
            ("movies since the 21st century", 2001, None),
            ("films through the twentieth century", None, 2000),
            ("20th-century movies and earlier", None, 2000),
            ("21st century films or later", 2001, None),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_strict_release_boundary_synonyms_filter_ranked_movies(self):
        for query, min_year, max_year in (
            ("movies prior to 2010", None, 2009),
            ("films earlier than 2000", None, 1999),
            ("movies subsequent to 2015", 2016, None),
            ("films later than 2020", 2021, None),
            ("movies prior to the 1990s", None, 1989),
            ("films subsequent to the eighties", 1990, None),
            ("movies prior to the 21st century", None, 2000),
            ("films subsequent to the twentieth century", 2001, None),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_inclusive_release_boundary_suffixes_filter_ranked_movies(self):
        for query, min_year, max_year in (
            ("movies from 2010 forward", 2010, None),
            ("movies from 2010 and after", 2010, None),
            ("films from 2010 and before", None, 2010),
            ("movies from the 1990s forward", 1990, None),
            ("films from the eighties and after", 1980, None),
            ("movies from the 2000s and before", None, 2009),
            ("20th century movies forward", 1901, None),
            ("twentieth century films and after", 1901, None),
            ("21st century movies and before", None, 2100),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.min_year, min_year)
                self.assertEqual(intent.max_year, max_year)
                self.assertTrue(ranked)
                self.assertTrue(all(
                    (min_year is None or movie.year >= min_year)
                    and (max_year is None or movie.year <= max_year)
                    for movie, _score in ranked
                ))

    def test_exact_release_year_has_natural_match_reason(self):
        intent = parse_search_intent("movies released in 2015", MOVIES)

        reason = build_match_reason(MOVIES[0], intent)

        self.assertIn("released in 2015", reason)
        self.assertNotIn("from 2015 to 2015", reason)

    def test_match_reason_preserves_low_dimension_preferences(self):
        cases = (
            ("no violence", "low action"),
            ("not scary", "low darkness"),
            ("without romance", "low romance"),
            ("romantic but not a comedy", "low humor"),
        )

        for query, expected_label in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                movie = rank_movies(MOVIES, intent, limit=1)[0][0]
                reason = build_match_reason(movie, intent)

                self.assertIn(expected_label, reason)

    def test_negated_sci_fi_alias_excludes_science_fiction(self):
        intent = parse_search_intent("A fast movie with no sci-fi", MOVIES)
        ranked = rank_movies(MOVIES, intent, limit=20)

        self.assertIn("science fiction", intent.exclude_themes)
        self.assertTrue(
            all("Science Fiction" not in movie.genres for movie, _score in ranked)
        )

    def test_horror_aliases_drive_horror_ranking_and_exclusion(self):
        horror_movie = MovieDNA(
            title="Haunted House",
            year=2026,
            country="USA",
            genres=["Horror"],
            themes=[],
            dimensions={},
            summary="A scary test movie.",
        )
        drama_movie = MovieDNA(
            title="Quiet House",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={},
            summary="A calm test movie.",
        )

        for alias in ("scary", "spooky", "frightening"):
            with self.subTest(alias=alias):
                intent = parse_search_intent(f"a {alias} movie", MOVIES)
                ranked = rank_movies([drama_movie, horror_movie], intent, limit=2)

                self.assertIn("horror", intent.include_themes)
                self.assertEqual(ranked[0][0].title, "Haunted House")

        excluded_intent = parse_search_intent("anything but scary", MOVIES)
        excluded_ranked = rank_movies(
            [horror_movie, drama_movie],
            excluded_intent,
            limit=2,
        )

        self.assertIn("horror", excluded_intent.exclude_themes)
        self.assertEqual([movie.title for movie, _score in excluded_ranked], ["Quiet House"])

    def test_rom_com_aliases_combine_romance_and_comedy(self):
        romantic_comedy = MovieDNA(
            title="Date Night",
            year=2026,
            country="USA",
            genres=["Romance", "Comedy"],
            themes=[],
            dimensions={"romance": 80, "humor": 80},
            summary="A test romantic comedy.",
        )
        serious_romance = MovieDNA(
            title="Long Goodbye",
            year=2026,
            country="USA",
            genres=["Romance", "Drama"],
            themes=[],
            dimensions={"romance": 80, "humor": 10},
            summary="A serious test romance.",
        )

        for query in (
            "a rom-com",
            "some rom-coms",
            "a romcom",
            "some romcoms",
            "a romantic comedy",
            "romantic comedies",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(
                    [serious_romance, romantic_comedy],
                    intent,
                    limit=2,
                )

                self.assertEqual(intent.include_themes, ["comedy", "romance"])
                self.assertEqual(intent.target_dimensions["romance"], 75)
                self.assertEqual(intent.target_dimensions["humor"], 75)
                self.assertEqual(ranked[0][0].title, "Date Night")

        for query in (
            "anything but a rom-com",
            "not a romcom",
            "no romcoms",
            "not a romantic comedy",
            "no romantic comedy",
            "without romantic comedy",
        ):
            with self.subTest(query=query):
                excluded = parse_search_intent(query, MOVIES)

                self.assertEqual(excluded.include_themes, [])
                self.assertEqual(excluded.exclude_themes, ["comedy", "romance"])
                self.assertEqual(excluded.target_dimensions["romance"], 10)
                self.assertEqual(excluded.target_dimensions["humor"], 10)

    def test_date_night_language_requests_romance(self):
        romance = MovieDNA(
            title="Evening Together",
            year=2026,
            country="USA",
            genres=["Romance"],
            themes=["love"],
            dimensions={"romance": 85},
            summary="A romantic test movie.",
        )
        action = MovieDNA(
            title="Solo Mission",
            year=2026,
            country="USA",
            genres=["Action"],
            themes=["survival"],
            dimensions={"romance": 5},
            summary="An action test movie.",
        )

        for query in ("a movie for date night", "a date-night movie"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([action, romance], intent, limit=2)

                self.assertEqual(intent.include_themes, ["romance"])
                self.assertEqual(intent.target_dimensions["romance"], 75)
                self.assertEqual(ranked[0][0].title, "Evening Together")

    def test_laughter_language_requests_comedy_and_humor(self):
        comedy = MovieDNA(
            title="Big Laughs",
            year=2026,
            country="USA",
            genres=["Comedy"],
            themes=[],
            dimensions={"humor": 85},
            summary="A funny test movie.",
        )
        drama = MovieDNA(
            title="Quiet Evening",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"humor": 10},
            summary="A serious test movie.",
        )

        for query in (
            "a movie that will make me laugh",
            "something laugh-out-loud",
            "I want to be laughing",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([drama, comedy], intent, limit=2)

                self.assertEqual(intent.include_themes, ["comedy"])
                self.assertEqual(intent.target_dimensions["humor"], 75)
                self.assertEqual(ranked[0][0].title, "Big Laughs")

    def test_action_comedy_aliases_combine_action_and_comedy(self):
        for query in ("an action comedy", "action comedies"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.include_themes, ["action", "comedy"])
                self.assertEqual(intent.exclude_themes, [])
                self.assertEqual(intent.target_dimensions["action"], 75)
                self.assertEqual(intent.target_dimensions["humor"], 75)

        for query in (
            "not an action comedy",
            "no action comedy",
            "without action comedies",
        ):
            with self.subTest(query=query):
                excluded = parse_search_intent(query, MOVIES)

                self.assertEqual(excluded.include_themes, [])
                self.assertEqual(excluded.exclude_themes, ["action", "comedy"])
                self.assertEqual(excluded.target_dimensions["action"], 10)
                self.assertEqual(excluded.target_dimensions["humor"], 10)

    def test_violence_terms_map_to_action_preferences(self):
        positive = parse_search_intent("a violent movie", MOVIES)
        reduced = parse_search_intent("something less violent", MOVIES)

        self.assertEqual(positive.include_themes, ["action"])
        self.assertEqual(positive.target_dimensions["action"], 75)
        self.assertEqual(reduced.include_themes, [])
        self.assertEqual(reduced.exclude_themes, [])
        self.assertEqual(reduced.target_dimensions["action"], 50)

        for query in ("no violence", "without violent movies"):
            with self.subTest(query=query):
                excluded = parse_search_intent(query, MOVIES)

                self.assertEqual(excluded.include_themes, [])
                self.assertEqual(excluded.exclude_themes, ["action"])
                self.assertEqual(excluded.target_dimensions["action"], 10)

    def test_low_and_compact_nonviolent_preferences_reduce_action(self):
        for query in (
            "low violence movies",
            "minimal violence movies",
            "hardly any action",
            "barely any violence",
            "not much action",
            "not a lot of violence",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.include_themes, [])
                self.assertEqual(intent.exclude_themes, [])
                self.assertEqual(intent.target_dimensions["action"], 30)

        for query, dimension, theme in (
            ("hardly any romance", "romance", "romance"),
            ("barely any humor", "humor", "comedy"),
            ("not much romance", "romance", "romance"),
            ("not a lot of humor", "humor", "comedy"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions[dimension], 30)
                self.assertNotIn(theme, intent.include_themes)
                self.assertNotIn(theme, intent.exclude_themes)

        nonviolent = parse_search_intent("nonviolent movies", MOVIES)

        self.assertEqual(nonviolent.include_themes, [])
        self.assertEqual(nonviolent.exclude_themes, ["action"])
        self.assertEqual(nonviolent.target_dimensions["action"], 10)

    def test_pacing_terms_set_the_requested_speed(self):
        slow_movie = MovieDNA(
            title="Quiet Journey",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"pacing": 35},
            summary="A deliberately paced test movie.",
        )
        fast_movie = MovieDNA(
            title="Quick Escape",
            year=2026,
            country="USA",
            genres=["Action"],
            themes=[],
            dimensions={"pacing": 85},
            summary="A fast-paced test movie.",
        )

        for query, target, expected_title in (
            ("something faster", 85, "Quick Escape"),
            ("something slower", 35, "Quiet Journey"),
            ("not fast", 35, "Quiet Journey"),
            ("without fast pacing", 35, "Quiet Journey"),
            ("not slow", 85, "Quick Escape"),
            ("without slow pacing", 85, "Quick Escape"),
            ("less fast-paced", 35, "Quiet Journey"),
            ("less slow", 85, "Quick Escape"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([slow_movie, fast_movie], intent, limit=2)

                self.assertEqual(intent.target_dimensions["pacing"], target)
                self.assertEqual(ranked[0][0].title, expected_title)

    def test_everyday_dislikes_exclude_instead_of_requesting(self):
        cases = (
            ("nothing scary for the kids", "horror"),
            ("nothing violent", "action"),
            ("I don't want anything violent", "action"),
            ("I dont want anything scary", "horror"),
            ("I don’t want to watch a horror movie", "horror"),
            ("I don't feel like watching a comedy", "comedy"),
            ("I'm not in the mood for a comedy", "comedy"),
            ("not looking for anything romantic", "romance"),
            ("I'm not into westerns", "western"),
            ("not a fan of musicals", "music"),
            ("my wife doesn't like horror", "horror"),
            ("a thriller that isn't scary", "horror"),
            ("I hate musicals", "music"),
            ("I can't stand horror", "horror"),
            ("tired of superhero movies", "superhero"),
        )
        for query, theme in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertIn(theme, intent.exclude_themes)
                self.assertNotIn(theme, intent.include_themes)

    def test_everyday_dislikes_cover_lists_countries_and_titles(self):
        listed = parse_search_intent("nothing scary or violent", MOVIES)
        self.assertEqual(listed.exclude_themes, ["action", "horror"])
        paired = parse_search_intent("I hate horror movies and musicals", MOVIES)
        self.assertEqual(paired.exclude_themes, ["horror", "music"])
        verb = parse_search_intent("I hate horror and love comedy", MOVIES)
        self.assertEqual(verb.exclude_themes, ["horror"])
        self.assertIn("comedy", verb.include_themes)
        separate = parse_search_intent("nothing scary, a funny comedy please", MOVIES)
        self.assertEqual(separate.exclude_themes, ["horror"])
        self.assertEqual(separate.include_themes, ["comedy"])
        contrast = parse_search_intent(
            "I don't want anything scary but a good comedy", MOVIES
        )
        self.assertEqual(contrast.exclude_themes, ["horror"])
        self.assertEqual(contrast.include_themes, ["comedy"])
        country = parse_search_intent("nothing American", MOVIES)
        self.assertEqual(country.excluded_countries, ["USA"])
        self.assertEqual(country.preferred_countries, [])
        title = parse_search_intent("I hated Inception, something different", MOVIES)
        self.assertEqual(title.excluded_titles, ["Inception"])
        self.assertEqual(title.reference_titles, [])

    def test_nothing_too_is_a_soft_limit(self):
        for query, dimension in (
            ("nothing too sad", "emotional_intensity"),
            ("nothing too scary", "darkness"),
            ("I don't want anything too scary", "darkness"),
            ("a mystery that isn't too dark", "darkness"),
            ("nothing super scary", "darkness"),
            ("nothing too violent or scary", "darkness"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertEqual(intent.target_dimensions[dimension], 40)
                self.assertEqual(intent.exclude_themes, [])
                self.assertNotIn("horror", intent.include_themes)

    def test_ruled_out_years_keep_the_other_side(self):
        for query, min_year, max_year in (
            ("nothing older than 2000", 2000, None),
            ("no movies before 2000", 2000, None),
            ("nothing pre-2000", 2000, None),
            ("I don't want anything older than 2010", 2010, None),
            ("horror but nothing made before 1980", 1980, None),
            ("nothing earlier than the 90s", 1990, None),
            ("nothing after 2000", None, 2000),
            ("no films newer than 1995", None, 1995),
            ("no later than 2000", None, 2000),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertEqual((intent.min_year, intent.max_year), (min_year, max_year))

    def test_negative_words_in_positive_requests_stay_positive(self):
        for query, theme in (
            ("nothing but action", "action"),
            ("nothing beats a good comedy", "comedy"),
            ("a man with nothing to lose, action and revenge", "action"),
            ("a story that isn't what it seems, mystery and crime", "mystery"),
            ("I don't mind horror", "horror"),
            ("it doesn't need romance", "romance"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertIn(theme, intent.include_themes)
                self.assertEqual(intent.exclude_themes, [])

    def test_positive_mood_terms_request_a_light_tone(self):
        light_movie = MovieDNA(
            title="Bright Day",
            year=2026,
            country="USA",
            genres=["Comedy"],
            themes=[],
            dimensions={"darkness": 15},
            summary="A light test movie.",
        )
        dark_movie = MovieDNA(
            title="Bleak Night",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 90},
            summary="A dark test movie.",
        )

        for query in (
            "a feel-good movie",
            "something lighthearted",
            "something lighter",
            "an uplifting film",
            "a cozy movie",
            "a cosy movie",
            "a heartwarming story",
            "a wholesome film",
            "something warm-hearted",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([dark_movie, light_movie], intent, limit=2)

                self.assertEqual(intent.target_dimensions["darkness"], 20)
                self.assertEqual(ranked[0][0].title, "Bright Day")

        lighter_reference = parse_search_intent(
            "Like The Dark Knight but lighter",
            MOVIES,
        )
        self.assertEqual(lighter_reference.target_dimensions["darkness"], 64)

    def test_relaxed_tone_terms_request_a_light_slow_movie(self):
        for query in (
            "a relaxing movie",
            "a calm film",
            "something calming",
            "a gentle story",
            "something laid-back",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions["darkness"], 20)
                self.assertEqual(intent.target_dimensions["pacing"], 35)

    def test_soft_light_tone_modifiers_invert_darkness(self):
        for query, target in (
            ("something kind of lighthearted", 40),
            ("a little lighter", 40),
            ("not too lighthearted", 60),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions["darkness"], target)
                self.assertNotIn("horror", intent.exclude_themes)

    def test_reduced_light_tone_terms_request_a_darker_movie(self):
        light_movie = MovieDNA(
            title="Bright Day",
            year=2026,
            country="USA",
            genres=["Comedy"],
            themes=[],
            dimensions={"darkness": 15},
            summary="A light test movie.",
        )
        dark_movie = MovieDNA(
            title="Bleak Night",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 90},
            summary="A dark test movie.",
        )

        for query in ("less lighthearted", "less uplifting"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([light_movie, dark_movie], intent, limit=2)

                self.assertEqual(intent.target_dimensions["darkness"], 80)
                self.assertEqual(ranked[0][0].title, "Bleak Night")

    def test_light_tone_modifiers_adjust_reference_dna_relatively(self):
        reference = MovieDNA(
            title="Balanced Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 30},
            summary="A moderately light reference movie.",
        )

        cases = (
            ("Like Balanced Story but more lighthearted", 5),
            ("Like Balanced Story but less lighthearted", 55),
            ("Like Balanced Story but less uplifting", 55),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, [reference])

                self.assertEqual(intent.reference_titles, ["Balanced Story"])
                self.assertEqual(intent.target_dimensions["darkness"], expected)

    def test_reference_movie_prefers_exact_title_over_subtitle(self):
        for query, expected_title in (
            ("Something like Dune but funnier", "Dune"),
            ("Something like Dune: Part Two but funnier", "Dune: Part Two"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                movie = next(
                    movie for movie in MOVIES
                    if movie.title == expected_title
                )

                self.assertEqual(intent.reference_titles, [expected_title])
                self.assertEqual(
                    intent.target_dimensions["visual_spectacle"],
                    movie.dimensions["visual_spectacle"],
                )
                self.assertGreater(
                    intent.target_dimensions["humor"],
                    movie.dimensions["humor"],
                )

    def test_reference_movie_matches_original_title_before_subtitle(self):
        movie = MovieDNA(
            title="Localized Fortress",
            original_title=(
                "Kakushi Toride no San Akunin: "
                "The Last Princess"
            ),
            year=1958,
            country="Japan",
            genres=["Adventure"],
            themes=[],
            dimensions={"action": 72},
            summary="A localized-title test movie.",
        )

        intent = parse_search_intent(
            "Movies like Kakushi Toride no San Akunin",
            [movie],
        )

        self.assertEqual(intent.reference_titles, ["Localized Fortress"])
        self.assertEqual(intent.target_dimensions["action"], 72)

    def test_reference_movie_prefers_longest_overlapping_title(self):
        overlapping_movies = [
            MovieDNA(
                title="Up",
                year=2009,
                country="USA",
                genres=["Animation"],
                themes=[],
                dimensions={"emotional_intensity": 20},
                summary="A short-title test movie.",
            ),
            MovieDNA(
                title="Up in the Air",
                year=2009,
                country="USA",
                genres=["Drama"],
                themes=[],
                dimensions={"emotional_intensity": 80},
                summary="A longer-title test movie.",
            ),
        ]

        intent = parse_search_intent("Like Up in the Air", overlapping_movies)

        self.assertEqual(intent.reference_titles, ["Up in the Air"])
        self.assertEqual(intent.target_dimensions["emotional_intensity"], 80)

    def test_reference_query_blends_distinct_movie_dna_profiles(self):
        intent = parse_search_intent(
            "Like Interstellar and Arrival",
            MOVIES,
        )
        references = [
            next(movie for movie in MOVIES if movie.title == title)
            for title in ("Interstellar", "Arrival")
        ]

        self.assertEqual(intent.reference_titles, ["Interstellar", "Arrival"])
        self.assertEqual(
            intent.target_dimensions["narrative_complexity"],
            round(sum(movie.dimensions["narrative_complexity"] for movie in references) / 2),
        )
        self.assertIn("Interstellar and Arrival", intent.explanation)

    def test_reference_query_fuzzy_matches_an_unmatched_list_item(self):
        references = [
            next(movie for movie in MOVIES if movie.title == title)
            for title in ("Interstellar", "Arrival")
        ]
        expected_complexity = round(
            sum(movie.dimensions["narrative_complexity"] for movie in references) / 2
        )

        for query, expected_titles in (
            ("Like Interstellar and Arival", ["Interstellar", "Arrival"]),
            ("Like Arival and Interstellar", ["Arrival", "Interstellar"]),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.reference_titles, expected_titles)
                self.assertEqual(
                    intent.target_dimensions["narrative_complexity"],
                    expected_complexity,
                )

    def test_negated_movie_title_is_excluded_instead_of_used_as_a_reference(self):
        for query in ("Not Titanic", "Avoid Titanic", "Anything but Titanic"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertEqual(intent.reference_titles, [])
                self.assertEqual(intent.excluded_titles, ["Titanic"])
                self.assertNotIn(
                    "Titanic",
                    [movie.title for movie, _score in ranked],
                )
                self.assertIn("Excluded Titanic", intent.explanation)

        reference_intent = parse_search_intent("Like Titanic", MOVIES)
        self.assertEqual(reference_intent.reference_titles, ["Titanic"])
        self.assertEqual(reference_intent.excluded_titles, [])

    def test_reference_movie_matching_normalizes_unicode(self):
        movies = [
            MovieDNA(
                title="Amélie",
                year=2001,
                country="France",
                genres=["Romance"],
                themes=[],
                dimensions={"romance": 85},
                summary="An accented-title test movie.",
            ),
            MovieDNA(
                title="Amaran",
                original_title="அமரன்",
                year=2024,
                country="India",
                genres=["Drama"],
                themes=[],
                dimensions={"emotional_intensity": 90},
                summary="A non-Latin-title test movie.",
            ),
        ]

        for query, expected_title in (
            ("Like Amelie", "Amélie"),
            ("Like அமரன்", "Amaran"),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, movies)

                self.assertEqual(intent.reference_titles, [expected_title])

    def test_reference_movie_matching_tolerates_confident_typos(self):
        intent = parse_search_intent(
            "Movies like Intersteller but funnier",
            MOVIES,
        )

        interstellar = next(movie for movie in MOVIES if movie.title == "Interstellar")
        self.assertEqual(intent.reference_titles, ["Interstellar"])
        self.assertEqual(
            intent.target_dimensions["visual_spectacle"],
            interstellar.dimensions["visual_spectacle"],
        )
        self.assertGreater(
            intent.target_dimensions["humor"],
            interstellar.dimensions["humor"],
        )

        article_intent = parse_search_intent(
            "Something like Dark Knigt but lighter",
            MOVIES,
        )
        self.assertEqual(article_intent.reference_titles, ["The Dark Knight"])
        self.assertEqual(article_intent.target_dimensions["darkness"], 64)

    def test_fuzzy_reference_matching_requires_an_explicit_cue(self):
        intent = parse_search_intent(
            "An intersteller journey through grief",
            MOVIES,
        )

        self.assertEqual(intent.reference_titles, [])

    def test_reference_title_traits_do_not_override_movie_dna(self):
        reference = MovieDNA(
            title="Slow Burn",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"pacing": 80},
            summary="A fast-moving test reference movie.",
        )

        matching_intent = parse_search_intent("Like Slow Burn", [reference])
        adjusted_intent = parse_search_intent(
            "Like Slow Burn but slow",
            [reference],
        )

        self.assertEqual(matching_intent.reference_titles, ["Slow Burn"])
        self.assertEqual(matching_intent.target_dimensions["pacing"], 80)
        self.assertEqual(adjusted_intent.target_dimensions["pacing"], 35)

    def test_explicit_reference_dna_does_not_require_title_in_query(self):
        reference = MovieDNA(
            title="Quiet Journey",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=["identity"],
            dimensions={"darkness": 40, "pacing": 35, "character_depth": 90},
            summary="A deliberately paced test reference movie.",
        )

        intent = parse_search_intent(
            "make it darker",
            [reference],
            reference_movie=reference,
        )

        self.assertEqual(intent.reference_titles, ["Quiet Journey"])
        self.assertEqual(intent.target_dimensions["darkness"], 65)
        self.assertEqual(intent.target_dimensions["pacing"], 35)
        self.assertEqual(intent.target_dimensions["character_depth"], 90)

    def test_ambiguous_franchise_base_is_not_silently_selected(self):
        franchise_movies = [
            MovieDNA(
                title="Example: Part One",
                year=2025,
                country="USA",
                genres=["Drama"],
                themes=[],
                dimensions={"darkness": 20},
                summary="First test movie.",
            ),
            MovieDNA(
                title="Example: Part Two",
                year=2026,
                country="USA",
                genres=["Drama"],
                themes=[],
                dimensions={"darkness": 80},
                summary="Second test movie.",
            ),
        ]

        intent = parse_search_intent("Something like Example", franchise_movies)

        self.assertEqual(intent.reference_titles, [])

    def test_negated_preferences_are_excluded(self):
        intent = parse_search_intent(
            "A mystery without romance and no horror",
            MOVIES,
        )

        self.assertIn("mystery", intent.include_themes)
        self.assertIn("romance", intent.exclude_themes)
        self.assertIn("horror", intent.exclude_themes)
        self.assertNotIn("romance", intent.include_themes)
        self.assertEqual(intent.target_dimensions["romance"], 10)

    def test_natural_negation_phrases_are_excluded(self):
        cases = (
            ("I don't want a horror movie", "horror"),
            ("Anything but comedy", "comedy"),
            ("I do not like romance", "romance"),
            ("Movies other than romance", "romance"),
            ("Don't show me horror", "horror"),
            ("Do not include action", "action"),
            ("Skip romance", "romance"),
            ("Leave out comedy", "comedy"),
        )

        for query, excluded_theme in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertIn(excluded_theme, intent.exclude_themes)
                self.assertNotIn(excluded_theme, intent.include_themes)
                self.assertTrue(
                    all(
                        excluded_theme not in " ".join(movie.genres + movie.themes).lower()
                        for movie, _score in ranked
                    )
                )

        country_intent = parse_search_intent("Leave out Indian movies", MOVIES)

        self.assertEqual(country_intent.preferred_countries, [])
        self.assertEqual(country_intent.excluded_countries, ["India"])

    def test_free_suffix_excludes_preferences(self):
        cases = (
            ("violence-free movies", "action", "action"),
            ("a romance-free comedy", "romance", "romance"),
            ("a horror-free mystery", "horror", None),
        )

        for query, excluded_theme, dimension in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies(MOVIES, intent, limit=20)

                self.assertIn(excluded_theme, intent.exclude_themes)
                self.assertNotIn(excluded_theme, intent.include_themes)
                if dimension is not None:
                    self.assertEqual(intent.target_dimensions[dimension], 10)
                self.assertTrue(
                    all(
                        excluded_theme
                        not in " ".join(movie.genres + movie.themes).lower()
                        for movie, _score in ranked
                    )
                )

    def test_less_modifier_does_not_add_positive_genre_preference(self):
        action_movie = MovieDNA(
            title="Loud Escape",
            year=2026,
            country="USA",
            genres=["Action"],
            themes=[],
            dimensions={"action": 90},
            summary="A test action movie.",
        )
        quieter_movie = MovieDNA(
            title="Quiet Escape",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"action": 50},
            summary="A test drama.",
        )

        less_intent = parse_search_intent("Something with less action", MOVIES)
        more_intent = parse_search_intent("Something with more action", MOVIES)

        self.assertEqual(less_intent.target_dimensions["action"], 50)
        self.assertNotIn("action", less_intent.include_themes)
        self.assertEqual(
            rank_movies([action_movie, quieter_movie], less_intent, limit=2)[0][0].title,
            "Quiet Escape",
        )
        self.assertIn("action", more_intent.include_themes)
        self.assertEqual(
            rank_movies([action_movie, quieter_movie], more_intent, limit=2)[0][0].title,
            "Loud Escape",
        )

    def test_positive_trait_adjusts_reference_movie_dna(self):
        reference = MovieDNA(
            title="Reference Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"humor": 20},
            summary="A serious test reference movie.",
        )
        funny_movie = MovieDNA(
            title="Funny Story",
            year=2026,
            country="USA",
            genres=["Comedy"],
            themes=[],
            dimensions={"humor": 75},
            summary="A funny test movie.",
        )
        serious_movie = MovieDNA(
            title="Serious Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"humor": 20},
            summary="A serious test movie.",
        )

        funny_intent = parse_search_intent(
            "Like Reference Story but funny",
            [reference, funny_movie, serious_movie],
        )
        funnier_intent = parse_search_intent(
            "Like Reference Story but more funny",
            [reference, funny_movie, serious_movie],
        )
        ranked = rank_movies(
            [funny_movie, serious_movie],
            funny_intent,
            limit=2,
        )

        self.assertEqual(funny_intent.target_dimensions["humor"], 75)
        self.assertEqual(funnier_intent.target_dimensions["humor"], 45)
        self.assertEqual(ranked[0][0].title, "Funny Story")

    def test_more_and_less_modifiers_adjust_all_reference_dimensions_relatively(self):
        reference = MovieDNA(
            title="Balanced Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={
                "emotional_intensity": 50,
                "pacing": 50,
                "world_building": 50,
            },
            summary="A balanced test reference movie.",
        )

        cases = (
            ("more emotional", "emotional_intensity", 75),
            ("less emotional", "emotional_intensity", 25),
            ("more fast", "pacing", 75),
            ("less fast", "pacing", 25),
            ("more slow", "pacing", 25),
            ("less slow", "pacing", 75),
            ("more world building", "world_building", 75),
            ("less world building", "world_building", 25),
        )
        for modifier, dimension, expected in cases:
            with self.subTest(modifier=modifier):
                intent = parse_search_intent(
                    f"Like Balanced Story but {modifier}",
                    [reference],
                )

                self.assertEqual(intent.reference_titles, ["Balanced Story"])
                self.assertEqual(intent.target_dimensions[dimension], expected)

    def test_comparatives_adjust_reference_movie_dna_relatively(self):
        reference = MovieDNA(
            title="Reference Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 90, "pacing": 50},
            summary="A dark, moderately paced reference movie.",
        )

        cases = (
            ("Like Reference Story but lighter", "darkness", 65),
            ("Like Reference Story but slower", "pacing", 25),
            ("Like Reference Story but faster", "pacing", 75),
        )
        for query, dimension, expected in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, [reference])

                self.assertEqual(intent.reference_titles, ["Reference Story"])
                self.assertEqual(intent.target_dimensions[dimension], expected)

    def test_complexity_synonyms_apply_one_consistent_reduction(self):
        reference = MovieDNA(
            title="Reference Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"narrative_complexity": 80},
            summary="A test reference movie.",
        )
        simpler_movie = MovieDNA(
            title="Simple Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"narrative_complexity": 55},
            summary="A straightforward test movie.",
        )
        complex_movie = MovieDNA(
            title="Complex Story",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"narrative_complexity": 80},
            summary="A complex test movie.",
        )

        for phrase in ("less complicated", "less confusing"):
            with self.subTest(phrase=phrase):
                intent = parse_search_intent(
                    f"Like Reference Story but {phrase}",
                    [reference, simpler_movie, complex_movie],
                )
                ranked = rank_movies([simpler_movie, complex_movie], intent, limit=2)

                self.assertEqual(intent.target_dimensions["narrative_complexity"], 55)
                self.assertEqual(ranked[0][0].title, "Simple Story")

    def test_negated_trait_aliases_exclude_matching_genres(self):
        intent = parse_search_intent(
            "Something mysterious but not romantic and not funny",
            MOVIES,
        )
        romantic_comedy = MovieDNA(
            title="Date Night",
            year=2026,
            country="USA",
            genres=["Romantic Comedy"],
            themes=[],
            dimensions={"mystery": 70, "romance": 80, "humor": 80},
            summary="A test romantic comedy.",
        )
        mystery_drama = MovieDNA(
            title="Hidden Clue",
            year=2026,
            country="USA",
            genres=["Mystery", "Drama"],
            themes=[],
            dimensions={"mystery": 70, "romance": 10, "humor": 10},
            summary="A test mystery drama.",
        )

        ranked = rank_movies([romantic_comedy, mystery_drama], intent, limit=2)

        self.assertEqual(intent.exclude_themes, ["comedy", "romance"])
        self.assertEqual(intent.target_dimensions["romance"], 10)
        self.assertEqual(intent.target_dimensions["humor"], 10)
        self.assertEqual([movie.title for movie, _score in ranked], ["Hidden Clue"])

    def test_positive_trait_survives_negated_alias_in_either_order(self):
        dark_drama = MovieDNA(
            title="Shadow Drama",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 80},
            summary="A dark test drama.",
        )
        light_drama = MovieDNA(
            title="Sunny Drama",
            year=2026,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 15},
            summary="A light test drama.",
        )
        for query in ("dark but not scary", "not scary but dark"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                ranked = rank_movies([light_drama, dark_drama], intent, limit=2)

                self.assertEqual(intent.target_dimensions["darkness"], 75)
                self.assertEqual(intent.exclude_themes, ["horror"])
                self.assertEqual(ranked[0][0].title, "Shadow Drama")

    def test_soft_preferences_do_not_become_hard_exclusions(self):
        intent = parse_search_intent(
            "I want something not too dark and kind of funny",
            MOVIES,
        )

        self.assertEqual(intent.target_dimensions["darkness"], 40)
        self.assertEqual(intent.target_dimensions["humor"], 60)
        self.assertNotIn("comedy", intent.exclude_themes)
        self.assertNotIn("comedy", intent.include_themes)

    def test_mild_quantity_modifiers_are_soft_preferences(self):
        cases = (
            ("a little bit scary", "darkness", "horror"),
            ("a little bit funny", "humor", "comedy"),
            ("a tiny bit romantic", "romance", "romance"),
            ("a bit of action", "action", "action"),
            ("a little bit of romance", "romance", "romance"),
            ("a tiny bit of romance", "romance", "romance"),
            ("a touch of mystery", "mystery", "mystery"),
            ("a hint of humor", "humor", "comedy"),
            ("mildly scary", "darkness", "horror"),
        )

        for query, dimension, theme in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions[dimension], 60)
                self.assertNotIn(theme, intent.include_themes)
                self.assertNotIn(theme, intent.exclude_themes)

    def test_bare_little_is_low_but_a_little_remains_mild(self):
        cases = (
            ("little humor", "humor", 30),
            ("a little humor", "humor", 60),
            ("little romance", "romance", 30),
            ("a little romance", "romance", 60),
            ("little mystery", "mystery", 30),
            ("a little mystery", "mystery", 60),
            ("little violence", "action", 30),
            ("a little violence", "action", 60),
        )

        for query, dimension, expected_target in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(
                    intent.target_dimensions[dimension],
                    expected_target,
                )

    def test_bare_few_is_low_but_a_few_remains_mild(self):
        cases = (
            ("few laughs", "humor", 30),
            ("a few laughs", "humor", 60),
            ("few twists", "plot_twists", 30),
            ("a few twists", "plot_twists", 60),
            ("few fights", "action", 30),
            ("a few fights", "action", 60),
        )

        for query, dimension, expected_target in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(
                    intent.target_dimensions[dimension],
                    expected_target,
                )

    def test_not_too_much_is_a_soft_preference(self):
        intent = parse_search_intent(
            "A tense thriller with not too much action",
            MOVIES,
        )

        self.assertEqual(intent.target_dimensions["action"], 40)
        self.assertNotIn("action", intent.exclude_themes)
        self.assertNotIn("action", intent.include_themes)
        self.assertIn("thriller", intent.include_themes)

    def test_without_quantity_is_a_soft_preference(self):
        cases = (
            ("a thriller without much action", 30),
            ("a thriller without a lot of action", 30),
            ("a thriller without too much action", 40),
        )

        for query, expected_target in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(
                    intent.target_dimensions["action"],
                    expected_target,
                )
                self.assertNotIn("action", intent.exclude_themes)
                self.assertNotIn("action", intent.include_themes)
                self.assertIn("thriller", intent.include_themes)

    def test_not_very_is_a_soft_preference(self):
        cases = (
            ("a thriller that is not very scary", "darkness", "horror"),
            ("a movie that is not very dark", "darkness", None),
            ("not very violent movies", "action", "action"),
            ("a mystery that is not very intense", "emotional_intensity", None),
        )

        for query, dimension, theme in cases:
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions[dimension], 40)
                if theme is not None:
                    self.assertNotIn(theme, intent.include_themes)
                    self.assertNotIn(theme, intent.exclude_themes)

    def test_negation_carries_across_coordinated_theme_list(self):
        intent = parse_search_intent("no horror or thriller movies", MOVIES)

        self.assertEqual(intent.exclude_themes, ["horror", "thriller"])
        self.assertNotIn("horror", intent.include_themes)
        self.assertNotIn("thriller", intent.include_themes)

    def test_negation_carries_across_coordinated_country_list(self):
        intent = parse_search_intent(
            "movies without Indian or Korean titles",
            MOVIES,
        )

        self.assertEqual(intent.excluded_countries, ["India", "South Korea"])
        self.assertEqual(intent.preferred_countries, [])

    def test_neither_nor_excludes_each_coordinated_preference(self):
        theme_intent = parse_search_intent(
            "neither action nor comedy",
            MOVIES,
        )
        country_intent = parse_search_intent(
            "neither Indian nor Korean movies",
            MOVIES,
        )

        self.assertEqual(theme_intent.include_themes, [])
        self.assertEqual(theme_intent.exclude_themes, ["action", "comedy"])
        self.assertEqual(theme_intent.target_dimensions["action"], 10)
        self.assertEqual(theme_intent.target_dimensions["humor"], 10)
        self.assertEqual(country_intent.preferred_countries, [])
        self.assertEqual(
            country_intent.excluded_countries,
            ["India", "South Korea"],
        )

    def test_negation_carries_across_comma_separated_lists(self):
        for query in (
            "no action, comedy, or romance movies",
            "no action, comedy, romance movies",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertEqual(
                    intent.exclude_themes,
                    ["action", "comedy", "romance"],
                )
                self.assertEqual(intent.include_themes, [])

        for query in (
            "movies without Indian, Korean, or Japanese titles",
            "movies without Indian, Korean, Japanese titles",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertEqual(
                    intent.excluded_countries,
                    ["India", "Japan", "South Korea"],
                )
                self.assertEqual(intent.preferred_countries, [])

    def test_negation_list_does_not_absorb_a_positive_clause(self):
        intent = parse_search_intent("not horror, just comedy", MOVIES)

        self.assertEqual(intent.exclude_themes, ["horror"])
        self.assertEqual(intent.include_themes, ["comedy"])

    def test_negation_does_not_cross_contrasting_clause(self):
        intent = parse_search_intent(
            "not horror but a funny thriller",
            MOVIES,
        )

        self.assertEqual(intent.exclude_themes, ["horror"])
        self.assertIn("thriller", intent.include_themes)

    def test_natural_aliases_map_to_movie_dna(self):
        intent = parse_search_intent(
            "A suspenseful high-energy thriller with big-screen visuals and huge twists",
            MOVIES,
        )

        self.assertIn("thriller", intent.include_themes)
        self.assertEqual(intent.target_dimensions["pacing"], 85)
        self.assertEqual(intent.target_dimensions["visual_spectacle"], 75)
        self.assertEqual(intent.target_dimensions["plot_twists"], 75)

    def test_thought_provoking_maps_to_narrative_complexity(self):
        intent = parse_search_intent("something thought-provoking and smart", MOVIES)

        self.assertEqual(intent.target_dimensions["narrative_complexity"], 75)

    def test_coming_of_age_language_maps_to_character_and_identity(self):
        for query in (
            "a bittersweet coming-of-age story",
            "a self-discovery drama",
            "a movie about finding yourself and personal growth",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions["character_depth"], 75)
                self.assertIn("identity", intent.include_themes)

    def test_character_study_language_maps_to_character_depth(self):
        for query in (
            "a quiet character study",
            "a drama with nuanced characters",
            "a movie with well-developed characters",
            "a story with complex characters",
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)

                self.assertEqual(intent.target_dimensions["character_depth"], 75)

    def test_exclusion_only_query_penalizes_matching_movies(self):
        intent = SearchIntent(
            target_dimensions={},
            exclude_themes=["horror"],
        )
        horror_movie = MovieDNA(
            title="Dark House",
            year=2026,
            country="USA",
            genres=["Horror"],
            themes=["survival"],
            dimensions={},
            summary="A test horror movie.",
        )
        comedy_movie = MovieDNA(
            title="Bright Day",
            year=2026,
            country="USA",
            genres=["Comedy"],
            themes=["friendship"],
            dimensions={},
            summary="A test comedy movie.",
        )

        self.assertLess(score_movie(horror_movie, intent), score_movie(comedy_movie, intent))


if __name__ == "__main__":
    unittest.main()
