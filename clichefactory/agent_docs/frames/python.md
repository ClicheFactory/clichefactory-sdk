# ClicheFactory from Python

```bash
pip install clichefactory
```

```python
import os
from clichefactory import factory

client = factory(api_key=os.environ["CLICHEFACTORY_API_KEY"])
```

Every method has an async twin (`extract_async`, `draft_model_async`, ...). Errors are `clichefactory.errors.ClicheFactoryError` subclasses with `info.code` and `info.hint`. The same calls are on the command line: `clichefactory draft`, `clichefactory extract`, `clichefactory configs`, `clichefactory balance`.

<!-- include: workflows -->
