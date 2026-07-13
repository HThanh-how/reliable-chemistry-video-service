from chemistry_video.classifier import RuleBasedChemistryClassifier


def test_classifier_accepts_reviewed_intents():
    classifier = RuleBasedChemistryClassifier()

    assert classifier.classify("Explain how the pH scale works").lesson.slug == "ph-scale"
    assert classifier.classify("Why are covalent bonds formed?").lesson.slug == "covalent-bonds"
    assert (
        classifier.classify("Compare ionic versus covalent bonds").lesson.slug
        == "ionic-vs-covalent"
    )


def test_classifier_rejects_substring_and_mention_false_positives():
    classifier = RuleBasedChemistryClassifier()

    assert classifier.classify("How does an elephant scale work?") is None
    assert classifier.classify("Compare photographic scale models") is None
    assert classifier.classify("List ionic liquids and covalent radii") is None
