# Override _pyinstaller_hooks_contrib's greedy hook-nltk.py so host ~/nltk_data
# corpora and nltk.chunk.named_entity (plus optional scipy/numpy/sklearn/matplotlib)
# are never auto-bundled; release build scripts explicitly bundle only
# averaged_perceptron_tagger_eng.
datas = []
hiddenimports = []
