import hashlib, json, math, secrets, sqlite3, time, os
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal
from fastapi import FastAPI, HTTPException
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

data = Path(__file__).parent / 'twiggy_genie_v1'
def load(name):
    return {row['id']:row for row in json.loads((data/f'{name}.json').read_text())}

restaurants = load('restaurants')
dishes = load('dishes')
menus = {r:[] for r in restaurants}
for dish in dishes.values():
    menus[dish['restaurant_id']].append(dish)

centers = dict(Bengaluru=(12.972,77.595), Mumbai=(19.076,72.878),
               Delhi=(28.614,77.209), Pune=(18.52,73.857),
               Chennai=(13.083,80.271), Hyderabad=(17.385,78.487))
class Profile(BaseModel):
    diet: Literal['veg','jain','eggetarian','nonveg']
    allergens: list[str]
    city: str
    budget: int = Field(500,gt=0)
    address: str = 'City centre'
    lat: float | None = Field(None,ge=-90,le=90)
    lng: float | None = Field(None,ge=-180,le=180)

class Cart(BaseModel):
    items: dict[str,int]
    total: int
    over_budget: bool
    extra_confirmation: bool
    confirmation_id: str | None = None
    expires_at: float | None = None

class Order(BaseModel):
    order_id: str
    cart: Cart
    status: str

@contextmanager
def transaction():
    db = sqlite3.connect(os.getenv('TWIGGY_DB','twiggy.db'))
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            yield db
    finally:
        db.close()

with transaction() as db:
    db.execute('CREATE TABLE IF NOT EXISTS users(uid TEXT PRIMARY KEY, profile TEXT, cart TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, uid TEXT, cart TEXT, created REAL, cancelled INTEGER)')

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

user = ContextVar('uid')
server = FastMCP('Twiggy',stateless_http=True,json_response=True)
transport = server.streamable_http_app()
app = FastAPI(lifespan=transport.router.lifespan_context)

@app.post('/api/eval/token')
def issue(profile:Profile):
    if profile.city not in centers or (profile.lat is None)!=(profile.lng is None):
        raise HTTPException(422,'Choose a supported city and supply both coordinates or neither')
    token = secrets.token_urlsafe(32)
    with transaction() as db:
        db.execute('INSERT INTO users VALUES(?,?,?)',(digest(token),profile.model_dump_json(),Cart(items={},total=0,over_budget=False,extra_confirmation=False).model_dump_json()))
    return {'token':token}

@app.middleware('http')
async def authenticate(request,call_next):
    if request.url.path.startswith('/mcp'):
        scheme,_,token = request.headers.get('authorization','').partition(' ')
        uid = digest(token)
        with transaction() as db:
            if scheme.lower()!='bearer' or not db.execute('SELECT 1 FROM users WHERE uid=?',(uid,)).fetchone():
                return JSONResponse({'error':'Invalid bearer token'},401)
        user.set(uid)
    return await call_next(request)

def state(db):
    profile,cart = db.execute('SELECT profile,cart FROM users WHERE uid=?',(user.get(),)).fetchone()
    return Profile.model_validate_json(profile), Cart.model_validate_json(cart)

def safe(p,d):
    allowed = {'veg':{'veg'},'jain':{'veg'},'eggetarian':{'egg','veg'},'nonveg':{'egg','veg','nonveg'}}
    blocked = {a.strip().lower().replace(' ','_').rstrip('s') for a in p.allergens}
    return (d['veg_type'] in allowed[p.diet] and (p.diet!='jain' or d['jain_friendly'])
            and not blocked.intersection(d['allergens']) and not ('egg' in blocked and d['veg_type']=='egg'))

def travel(p,r):
    lat,lng = centers[p.city] if p.lat is None else (p.lat,p.lng)
    km = 111.2*math.hypot(lat-r['lat'],(lng-r['lng'])*math.cos(math.radians(lat)))
    return math.ceil(km*3)

class Match(BaseModel):
    id:str
    name:str
    cuisine:str
    rating:float
    dish_id:str
    price:int
    eta:int

@server.tool()
def search_restaurants(cuisine:str='',veg:bool=False,max_price:int|None=None,min_rating:float=0,max_eta:int=180,min_spice:int=1,query:str='')->list[Match]:
    """Find open local restaurants with their cheapest matching eligible dish. ETA in minutes."""
    with transaction() as db:
        p,_ = state(db)
    results=[]
    for rid,r in restaurants.items():
        if not r['is_open'] or r['city']!=p.city or cuisine.lower() not in r['cuisine'].lower() or r['rating']<min_rating:
            continue
        for d in sorted(menus[rid],key=lambda x:x['price']):
            eta = travel(p,r)+d['prep_minutes']
            if (safe(p,d) and (not veg or d['veg_type']=='veg') and eta<=max_eta
                and query.lower() in (r['name']+' '+d['name']).lower()
                and d['price']<=(max_price if max_price is not None else p.budget) and d['spice_level']>=min_spice):
                results.append(Match(**r,dish_id=d['id'],price=d['price'],eta=eta))
                break
    return results

class Dish(BaseModel):
    id:str
    restaurant_id:str
    name:str
    veg_type:str
    jain_friendly:bool
    spice_level:int
    allergens:list[str]
    price:int
    rating:float
    prep_minutes:int
    eta:int

@server.tool()
def get_menu(restaurant_id:str)->list[Dish]:
    """Return diet and allergy compatible dishes for an open local restaurant."""
    with transaction() as db:
        p,_ = state(db)
    r=restaurants[restaurant_id]
    if not r['is_open'] or r['city']!=p.city:
        raise ValueError('Restaurant unavailable')
    return [Dish(**d,eta=travel(p,r)+d['prep_minutes']) for d in menus[restaurant_id] if safe(p,d)]

def validate(p,items):
    if len({dishes[i]['restaurant_id'] for i in items})>1:
        raise ValueError('Choose one restaurant')
    for i in items:
        d=dishes[i]
        r=restaurants[d['restaurant_id']]
        if not safe(p,d) or not r['is_open'] or r['city']!=p.city:
            raise ValueError('Dish unavailable or conflicts with profile')
    total=sum(dishes[i]['price']*n for i,n in items.items())
    return Cart(items=items,total=total,over_budget=total>p.budget,extra_confirmation=total>2000)

def save(db,c):
    db.execute('UPDATE users SET cart=? WHERE uid=?',(c.model_dump_json(),user.get()))
    return c

@server.tool()
def add_to_cart(dish_id:str,quantity:int=1,replace:bool=False)->Cart:
    """Increment quantity, or set absolute quantity with replace=true. Zero removes. Any edit invalidates preview."""
    with transaction() as db:
        p,c=state(db)
        if quantity<0 or dish_id not in dishes:
            raise ValueError('Invalid dish or quantity')
        if quantity:
            c.items[dish_id]=quantity+(0 if replace else c.items.get(dish_id,0))
        else:
            c.items.pop(dish_id,None)
        return save(db,validate(p,c.items))

@server.tool()
def view_cart()->Cart:
    """View current user cart."""
    with transaction() as db:
        p,c=state(db)
        return validate(p,c.items)

@server.tool()
def preview_order()->Cart:
    """Show total and issue a single-use five-minute confirmation. Wait for explicit approval."""
    with transaction() as db:
        p,c=state(db)
        if not c.items:
            raise ValueError('Empty cart')
        c=validate(p,c.items)
        c.confirmation_id=secrets.token_urlsafe(24)
        c.expires_at=time.time()+300
        return save(db,c)

@server.tool()
def place_order(confirmation_id:str,approve_budget:bool=False,confirm_again:bool=False)->Order:
    """Only after approval. Ask again above INR 2000 and request explicit budget override if needed."""
    with transaction() as db:
        p,c=state(db)
        if not c.confirmation_id or c.confirmation_id!=confirmation_id or time.time()>=c.expires_at:
            raise ValueError('Preview missing, changed or expired')
        fresh=validate(p,c.items)
        if fresh.total!=c.total or (fresh.over_budget and not approve_budget) or (fresh.extra_confirmation and not confirm_again):
            raise ValueError('Review total and ask for additional approval')
        oid=secrets.token_hex(12)
        db.execute('INSERT INTO orders VALUES(?,?,?,?,0)',(oid,user.get(),fresh.model_dump_json(),time.time()))
        save(db,validate(p,{}))
        return Order(order_id=oid,cart=fresh,status='PLACED')

def lookup(order_id,cancel=False):
    with transaction() as db:
        row=db.execute('SELECT cart,created,cancelled FROM orders WHERE id=? AND uid=?',(order_id,user.get())).fetchone()
        if not row:
            raise ValueError('Order not found')
        cart,created,cancelled=row
        stage=max(0,min(4,int((time.time()-created)//30)))
        if cancel and not cancelled:
            if stage>=2:
                raise ValueError('Too late to cancel')
            db.execute('UPDATE orders SET cancelled=1 WHERE id=? AND uid=?',(order_id,user.get()))
            cancelled=True
        status='CANCELLED' if cancelled else ['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED'][stage]
        return Order(order_id=order_id,cart=Cart.model_validate_json(cart),status=status)

@server.tool()
def track_order(order_id:str)->Order:
    """Read simulated order status."""
    return lookup(order_id)

@server.tool()
def cancel_order(order_id:str)->Order:
    """Cancel before preparation."""
    return lookup(order_id,True)

app.mount('/',transport)
