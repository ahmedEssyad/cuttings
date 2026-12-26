# cuttings-images

```bash
cuttings-images --keywords "puppies,kittens" --limit 10
```

The pictures go to `downloads/<keyword>/`. See [all arguments](arguments.md) and [examples](examples.md).

From Python:

```python
from cuttings.search.images.client import ImageSearch

paths, errors = ImageSearch().download({"keywords": "puppies,kittens", "limit": 10})
```

`paths` maps each keyword to the files saved; `errors` counts the failures.
