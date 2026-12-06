"""Smart fridge contents, shopping list and the last suggested recipe (saved to kitchen.json)."""
import json
from pathlib import Path

DEFAULT_FRIDGE = ['молоко', 'яйца', 'сыр', 'курица', 'яблоки', 'сок', 'йогурт', 'сливочное масло', 'помидоры']
FILE = Path(__file__).resolve().parents[2] / 'kitchen.json'


def _norm(item):
    return ' '.join(str(item).strip().lower().split())


class Kitchen:
    def __init__(self, path=FILE):
        self.path = path
        self.fridge = list(DEFAULT_FRIDGE)
        self.shopping = []
        self.recipe = ''
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.fridge = [_norm(i) for i in data.get('fridge', self.fridge) if _norm(i)]
            self.shopping = [_norm(i) for i in data.get('shopping', []) if _norm(i)]
            self.recipe = str(data.get('recipe', ''))
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps({'fridge': self.fridge, 'shopping': self.shopping, 'recipe': self.recipe},
                                            ensure_ascii=False, indent=1), encoding='utf-8')
        except OSError:
            pass

    def context(self):
        return ('Сейчас в умном холодильнике: %s. Список покупок: %s.' %
                (', '.join(self.fridge) or 'пусто', ', '.join(self.shopping) or 'пуст'))

    def set_recipe(self, recipe):
        """recipe: dict {title, ingredients, steps, missing} from Gemini, or text."""
        if isinstance(recipe, dict):
            lines = [str(recipe.get('title', 'Рецепт')).upper(), '']
            ingredients = recipe.get('ingredients') or []
            if ingredients:
                lines.append('Ингредиенты:')
                for item in ingredients:
                    mark = '✓' if any(_norm(item).startswith(f) or f in _norm(item) for f in self.fridge) else '✗'
                    lines.append('  %s %s' % (mark, item))
                lines.append('')
            steps = recipe.get('steps') or []
            if steps:
                lines.append('Приготовление:')
                lines += ['  %d. %s' % (i + 1, s) for i, s in enumerate(steps)]
            text = '\n'.join(lines).strip()
        else:
            text = str(recipe).strip()
        if text:
            self.recipe = text; self.save()
        return text

    def apply(self, action):
        """Actions: shop_add:<item>, shop_remove:<item>, shop_clear, shop_bought, fridge_add:<item>, fridge_remove:<item>."""
        name, _, arg = action.partition(':')
        item = _norm(arg)
        message = None
        if name == 'shop_add' and item:
            if item not in self.shopping: self.shopping.append(item)
            message = 'Список покупок: добавлено «%s»' % item
        elif name == 'shop_remove' and item:
            self.shopping = [i for i in self.shopping if i != item]
            message = 'Список покупок: удалено «%s»' % item
        elif name == 'shop_clear':
            self.shopping = []; message = 'Список покупок очищен'
        elif name == 'shop_bought':
            for i in self.shopping:
                if i not in self.fridge: self.fridge.append(i)
            self.shopping = []; message = 'Покупки разложены в холодильник'
        elif name == 'fridge_add' and item:
            if item not in self.fridge: self.fridge.append(item)
            self.shopping = [i for i in self.shopping if i != item]
            message = 'Холодильник: добавлено «%s»' % item
        elif name == 'fridge_remove' and item:
            self.fridge = [i for i in self.fridge if i != item]
            message = 'Холодильник: закончилось «%s»' % item
        if message:
            self.save()
        return message

    def shopping_text(self):
        return 'Список покупок NOVA:\n' + '\n'.join('☐ ' + i for i in self.shopping) if self.shopping else 'Список покупок пуст'
