import asyncio, httpx, os
from contextlib import asynccontextmanager
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

base=os.getenv('BASE_URL','http://127.0.0.1:8000')
@asynccontextmanager
async def client():
    profile=dict(city='Bengaluru',diet='veg',allergens=['peanut'],budget=500)
    token=httpx.post(base+'/api/eval/token',json=profile).json()['token']
    async with streamablehttp_client(base+'/mcp',headers={'Authorization':'Bearer '+token}) as (read,write,_):
        async with ClientSession(read,write) as s:
            await s.initialize()
            tools=(await s.list_tools()).tools
            assert len(tools)==8 and all(t.outputSchema for t in tools)
            async def call(name,fail=False,**args):
                result=await s.call_tool(name,args)
                assert bool(result.isError)==fail, (name,result.content)
                return result.structuredContent
            yield call

async def test():
    assert httpx.post(base+'/mcp').status_code==401
    async with client() as a,client() as b:
        print(await a('search_restaurants',max_price=299,min_spice=4,max_eta=30))
        menu=(await a('get_menu',restaurant_id='R001'))['result']
        assert menu and all(d['veg_type']=='veg' and 'peanut' not in d['allergens'] for d in menu)
        await a('add_to_cart',True,dish_id='D0002')
        await a("add_to_cart",True,dish_id="D0010")  # peanut
        await a("add_to_cart",True,dish_id="D0305")  # closed
        await a('add_to_cart',dish_id='D0001')
        assert not (await b('view_cart'))['items']
        old=(await a('preview_order'))['confirmation_id']
        await a('add_to_cart',dish_id='D0001',quantity=9)
        await a('place_order',True,confirmation_id=old)
        cid=(await a('preview_order'))['confirmation_id']
        await a('place_order',True,confirmation_id=cid,approve_budget=True)
        await a('place_order',True,confirmation_id=cid,confirm_again=True)
        args=dict(confirmation_id=cid,approve_budget=True,confirm_again=True)
        await b('place_order',True,**args)
        oid=(await a('place_order',**args))['order_id']
        await a('place_order',True,**args)
        await b('track_order',True,order_id=oid)
        await b('cancel_order',True,order_id=oid)
        assert (await a('cancel_order',order_id=oid))['status']=='CANCELLED'
        assert (await a('track_order',order_id=oid))['status']=='CANCELLED'
    print('MCP smoke test passed')

asyncio.run(test())
