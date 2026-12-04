import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:geolocator/geolocator.dart';
import 'package:http/http.dart' as http;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:uuid/uuid.dart';
import 'queue.dart';
import 'pairing.dart';

void main() { WidgetsFlutterBinding.ensureInitialized(); runApp(const GeoPulseApp()); }
class GeoPulseApp extends StatelessWidget {
  const GeoPulseApp({super.key});
  @override Widget build(BuildContext context) => MaterialApp(title:'GeoPulse', theme:ThemeData(brightness:Brightness.dark, colorSchemeSeed:const Color(0xff2ad1b0), useMaterial3:true),home:const Home());
}
class Home extends StatefulWidget {
  final Future<LocationQueue> Function()? openQueue;
  const Home({super.key,this.openQueue});
  @override State<Home> createState()=>_HomeState();
}
class _HomeState extends State<Home> with WidgetsBindingObserver {
  final url=TextEditingController(text:const String.fromEnvironment('API_URL',defaultValue:'https://localhost'));
  final trackerUrl=TextEditingController(text:const String.fromEnvironment('API_URL',defaultValue:'https://localhost'));
  final email=TextEditingController(),password=TextEditingController(),deviceToken=TextEditingController();
  final storage=const FlutterSecureStorage();
  LocationQueue? queue;
  String access='',workspace='',status='Tracking is off. No location is collected.';
  bool tracking=false,starting=false,flushing=false,operator=false,connecting=false,polling=false;
  int buffered=0,acknowledged=0,filtered=0,tab=0;
  String operatorStatus='';
  Uri? operatorServer;
  TrackerPairing? savedPairing,activePairing;
  List<Map<String,dynamic>> workspaces=[];
  Timer? retryTimer,refreshTimer;
  StreamSubscription<Position>? positions;
  List<Map<String,dynamic>> devices=[],alerts=[];
  @override void initState() {super.initState();WidgetsBinding.instance.addObserver(this);_initialize();}
  Future<void> _initialize() async {
    queue=await (widget.openQueue?.call() ?? LocationQueue.open());
    final binding=await storage.read(key:'tracker_pairing');
    if(!mounted)return;
    if(binding!=null){
      final stored=jsonDecode(binding) as Map<String,dynamic>;
      savedPairing=TrackerPairing(stored['server'] as String, stored['token'] as String);
      trackerUrl.text=savedPairing!.base.toString();
      deviceToken.text=savedPairing!.token;
    }
    buffered=await queue!.count();
    if(!mounted)return;
    retryTimer=Timer.periodic(const Duration(seconds:10),(_){if(tracking)_flush();});
    setState((){});
    await _restoreOperator();
  }

  @override void didChangeAppLifecycleState(AppLifecycleState state) {
    if((state==AppLifecycleState.inactive || state==AppLifecycleState.hidden ||
        state==AppLifecycleState.paused || state==AppLifecycleState.detached) && tracking){
      unawaited(_stop());
    }
  }

  Future<void> _restoreOperator() async {
    if(connecting)return;
    connecting=true;
    try{
      final session=await storage.read(key:'operator_session');
      if(session==null||!mounted)return;
      final stored=jsonDecode(session) as Map<String,dynamic>;
      final server=httpsServer(stored['server'] as String);
      url.text=server.toString();
      await _renew(server,stored['token'] as String);
      final response=await http.get(apiEndpoint(server,'/workspaces'),
        headers:{'Authorization':'Bearer $access'}).timeout(const Duration(seconds:15));
      if(response.statusCode!=200)throw const FormatException('Unable to recover workspace.');
      await _openWorkspaces(server,List<Map<String,dynamic>>.from(jsonDecode(response.body)));
    }catch(_){
      if(mounted)setState(()=>operatorStatus='Could not restore the session. Sign in to reconnect.');
    }finally{
      if(mounted)setState(()=>connecting=false);
    }
  }

  Future<void> _storeOperator(Uri server,String token) => storage.write(
    key:'operator_session',value:jsonEncode({'server':server.toString(),'token':token}),
  );

  Future<void> _openWorkspaces(Uri server,List<Map<String,dynamic>> available) async {
    if(available.isEmpty)throw const FormatException('No workspace membership.');
    if(!mounted)return;
    setState((){
      operatorServer=server;
      workspaces=available;
      workspace=available.first['id'] as String;
      operator=true;
      operatorStatus='';
    });
    await _refresh();
    if(!mounted||!operator)return;
    refreshTimer?.cancel();
    refreshTimer=Timer.periodic(const Duration(seconds:5),(_)=>_refresh());
  }

  Future<void> _login() async {
    if(connecting)return;
    setState(()=>connecting=true);
    try{
      final server=httpsServer(url.text);
      final r=await http.post(apiEndpoint(server,'/auth/login'),headers:{'Content-Type':'application/json'},
        body:jsonEncode({'email':email.text,'password':password.text})).timeout(const Duration(seconds:20));
      if(r.statusCode!=200)throw const FormatException('Login rejected.');
      final body=jsonDecode(r.body);
      if(!mounted)return;
      password.clear();
      access=body['access_token'] as String;
      await _storeOperator(server,body['refresh_token'] as String);
      await _openWorkspaces(server,List<Map<String,dynamic>>.from(body['workspaces']));
    }on FormatException catch(e){
      if(mounted)setState(()=>operatorStatus=e.message);
    }catch(_){
      if(mounted)setState(()=>operatorStatus='Could not reach the server. Try again.');
    }finally{
      if(mounted)setState(()=>connecting=false);
    }
  }

  Future<void> _renew(Uri server,String token) async {
    final renewed=await http.post(apiEndpoint(server,'/auth/refresh'),
      headers:{'Content-Type':'application/json'},body:jsonEncode({'refresh_token':token}))
      .timeout(const Duration(seconds:15));
    if(renewed.statusCode==401){
      await storage.delete(key:'operator_session');
      throw const FormatException('Session expired. Sign in again.');
    }
    if(renewed.statusCode!=200)throw Exception('Session renewal unavailable.');
    final body=jsonDecode(renewed.body);
    access=body['access_token'] as String;
    await _storeOperator(server,body['refresh_token'] as String);
  }

  Future<http.Response> _get(Uri server,String scope,String path) async {
    Future<http.Response> request()=>http.get(apiEndpoint(server,path),
      headers:{'Authorization':'Bearer $access','X-Workspace-ID':scope}).timeout(const Duration(seconds:15));
    var response=await request();
    if(response.statusCode==401){
      final session=await storage.read(key:'operator_session');
      if(session==null)throw const FormatException('Session expired. Sign in again.');
      final stored=jsonDecode(session) as Map<String,dynamic>;
      if(stored['server']!=server.toString())throw const FormatException('The API server changed. Sign in again.');
      await _renew(server,stored['token'] as String);
      response=await request();
    }
    if(response.statusCode!=200)throw Exception('API request failed (${response.statusCode}).');
    return response;
  }

  Future<void> _refresh() async {
    final server=operatorServer,scope=workspace;
    if(!operator||polling||server==null)return;
    polling=true;
    try{
      final d=await _get(server,scope,'/devices');
      final a=await _get(server,scope,'/alerts');
      if(mounted&&operator&&workspace==scope){
        setState((){
          devices=List<Map<String,dynamic>>.from(jsonDecode(d.body));
          alerts=List<Map<String,dynamic>>.from(jsonDecode(a.body));
          operatorStatus='';
        });
      }
    }on FormatException catch(e){
      if(mounted&&operator){
        refreshTimer?.cancel();
        setState((){
          operator=false;devices=[];alerts=[];access='';operatorStatus=e.message;
        });
      }
    }catch(_){
      if(mounted&&operator)setState(()=>operatorStatus='Could not refresh fleet data. Retrying.');
    }finally{
      polling=false;
      if(mounted&&operator&&workspace!=scope)unawaited(_refresh());
    }
  }

  void _changeWorkspace(String? next){
    if(next==null||next==workspace)return;
    setState((){workspace=next;devices=[];alerts=[];operatorStatus='Loading workspace…';});
    unawaited(_refresh());
  }

  Future<void> _signOut() async {
    // Wait for an in-progress refresh rotation before revoking the current credential.
    if(polling||connecting)return;
    final server=operatorServer;
    if(server==null)return;
    refreshTimer?.cancel();
    setState((){
      operator=false;connecting=true;access='';workspace='';workspaces=[];devices=[];alerts=[];
      operatorStatus='';
    });
    try{
      final session=await storage.read(key:'operator_session');
      await storage.delete(key:'operator_session');
      if(session!=null){
        final stored=jsonDecode(session) as Map<String,dynamic>;
        if(stored['server']==server.toString()){
          await http.post(apiEndpoint(server,'/auth/logout'),headers:{'Content-Type':'application/json'},
            body:jsonEncode({'refresh_token':stored['token']})).timeout(const Duration(seconds:10));
        }
      }
    }catch(_){
      if(mounted)setState(()=>operatorStatus='Signed out locally. Server logout could not be confirmed.');
    }finally{
      if(mounted)setState(()=>connecting=false);
    }
  }

  Future<void> _start() async {
    if(starting||flushing)return;
    setState(()=>starting=true);
    try{
      await _startWithConsent();
    }on FormatException catch(e){
      if(mounted)setState(()=>status=e.message);
    }catch(_){
      if(mounted)setState(()=>status='Could not start GPS tracking.');
    }finally{
      if(mounted)setState(()=>starting=false);
    }
  }

  Future<void> _startWithConsent() async {
    final locationQueue=queue;
    if(locationQueue==null||deviceToken.text.trim().isEmpty){
      setState(()=>status='Enter a provisioned device token.');return;
    }
    final pairing=TrackerPairing(trackerUrl.text,deviceToken.text);
    if(!pairing.acceptsPending(savedPairing,await locationQueue.count())){
      if(mounted)setState(()=>status='Buffered locations belong to an earlier pairing. Keep that pairing or delete the queue before changing devices.');
      return;
    }
    if(!mounted)return;
    final confirmed=await showDialog<bool>(context:context,builder:(context)=>AlertDialog(title:const Text('Start location sharing?'),content:const Text('Your GPS position, speed and heading will be sent to this workspace while this app is visible. If offline, positions remain on this device until you reconnect while tracking. You can stop and delete buffered data at any time.'),actions:[TextButton(onPressed:()=>Navigator.pop(context,false),child:const Text('Cancel')),FilledButton(onPressed:()=>Navigator.pop(context,true),child:const Text('Start tracking'))]));
    if(confirmed!=true||!mounted)return;
    if(!await Geolocator.isLocationServiceEnabled()){if(mounted)setState(()=>status='Enable location services first.');return;}
    var permission=await Geolocator.checkPermission();
    if(permission==LocationPermission.denied)permission=await Geolocator.requestPermission();
    if(permission!=LocationPermission.always&&permission!=LocationPermission.whileInUse){
      if(mounted)setState(()=>status='Location permission was not granted. Tracking stays off.');return;
    }
    await storage.write(key:'tracker_pairing',value:jsonEncode(pairing.toJson()));
    if(!mounted||WidgetsBinding.instance.lifecycleState!=AppLifecycleState.resumed)return;
    savedPairing=pairing;
    activePairing=pairing;
    setState((){tracking=true;status='TRACKING ON · foreground only';});
    positions=Geolocator.getPositionStream(locationSettings:const LocationSettings(accuracy:LocationAccuracy.high,distanceFilter:10)).listen((p) async {
      if(!tracking||activePairing!=pairing)return;
      await locationQueue.add({'event_id':const Uuid().v4(),'recorded_at':p.timestamp.toUtc().toIso8601String(),'lng':p.longitude,'lat':p.latitude,'speed':p.speed.clamp(0,150),'bearing':p.heading<0?0:p.heading%360,'accuracy':p.accuracy.clamp(0,10000),'source':'mobile'});
      await _flush();
    },onError:(Object e){if(mounted)setState(()=>status='GPS unavailable. Check location settings.');});
    await _flush();
  }

  Future<void> _flush() async {
    final pairing=activePairing,locationQueue=queue;
    if(flushing||!tracking||pairing==null||locationQueue==null)return;
    flushing=true;
    try{
      final points=await locationQueue.pending();
      if(points.isEmpty||!tracking||activePairing!=pairing)return;
      final r=await http.post(apiEndpoint(pairing.base,'/locations/batch'),
        headers:{'Content-Type':'application/json','Authorization':'Bearer ${pairing.token}'},
        body:jsonEncode({'points':points})).timeout(const Duration(seconds:20));
      if(r.statusCode==202){
        final result=jsonDecode(r.body) as Map<String,dynamic>;
        final accepted=(result['inserted'] as int)+(result['duplicates'] as int);
        final discarded=result['filtered'] as int;
        if(accepted<0||discarded<0||accepted+discarded!=points.length)throw const FormatException('Incomplete batch acknowledgement.');
        await locationQueue.acknowledge(points);
        acknowledged+=accepted;
        filtered+=discarded;
        if(mounted&&tracking)setState(()=>status='TRACKING ON · foreground only');
      }else if(r.statusCode==401){
        await _stop();
        if(mounted)setState(()=>status='Device disabled or token revoked. Tracking stopped.');
      }else if(mounted&&tracking){
        setState(()=>status='Upload failed (${r.statusCode}). Points remain queued.');
      }
    }catch(_){
      if(mounted&&tracking)setState(()=>status='Upload unavailable. Points remain queued for retry.');
    }finally{
      if(mounted){
        buffered=await locationQueue.count();
        if(mounted)setState(()=>flushing=false);
      }
    }
  }

  Future<void> _stop() async {
    tracking=false;activePairing=null;
    await positions?.cancel();positions=null;
    if(mounted)setState(()=>status='Tracking is off. No new location is collected.');
  }
  @override void dispose(){WidgetsBinding.instance.removeObserver(this);retryTimer?.cancel();refreshTimer?.cancel();positions?.cancel();queue?.close();for(final c in [url,trackerUrl,email,password,deviceToken]){c.dispose();}super.dispose();}
  @override Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:const Text('GeoPulse'),actions:[if(operator)IconButton(icon:const Icon(Icons.logout),onPressed:()=>unawaited(_signOut()))]),bottomNavigationBar:NavigationBar(selectedIndex:tab,onDestinationSelected:(i)=>setState(()=>tab=i),destinations:const [NavigationDestination(icon:Icon(Icons.map_outlined),label:'Operator'),NavigationDestination(icon:Icon(Icons.my_location),label:'Tracker')]),body:tab==1?_tracking():operator?_operations():_loginForm());
  Widget _loginForm()=>ListView(padding:const EdgeInsets.all(24),children:[const Text('Your operations, in focus.',style:TextStyle(fontSize:28,fontWeight:FontWeight.w600)),const SizedBox(height:24),TextField(controller:url,decoration:const InputDecoration(labelText:'HTTPS API URL')),TextField(controller:email,decoration:const InputDecoration(labelText:'Email')),TextField(controller:password,obscureText:true,decoration:const InputDecoration(labelText:'Password')),const SizedBox(height:20),FilledButton(onPressed:connecting?null:_login,child:const Text('Open workspace')),Text(operatorStatus)]);
  Widget _tracking()=>ListView(padding:const EdgeInsets.all(24),children:[Icon(tracking?Icons.gps_fixed:Icons.gps_off,size:64,color:tracking?Colors.tealAccent:Colors.grey),const SizedBox(height:24),Text(status,style:const TextStyle(fontSize:20)),const SizedBox(height:20),TextField(controller:trackerUrl,enabled:!tracking&&!starting,decoration:const InputDecoration(labelText:'HTTPS API URL')),TextField(controller:deviceToken,enabled:!tracking&&!starting,obscureText:true,decoration:const InputDecoration(labelText:'Provisioned device token')),const SizedBox(height:20),FilledButton(onPressed:starting?null:tracking?_stop:_start,child:Text(tracking?'Stop tracking':'Start with consent')),const SizedBox(height:16),Text('$buffered points waiting for acknowledgement'),Text('$acknowledged acknowledged · $filtered filtered by server'),TextButton(onPressed:tracking||starting||flushing?null:()async{await queue?.clear();buffered=0;if(mounted)setState((){});},child:const Text('Delete buffered locations')),const Text('Background collection is not enabled in this milestone. Leaving the app stops collection. Stored events upload only after you explicitly resume tracking.')]);
  Widget _operations(){final positioned=devices.where((d)=>d['lat']!=null&&d['lng']!=null).toList();return Column(children:[Padding(padding:const EdgeInsets.symmetric(horizontal:16),child:DropdownButton<String>(
    value:workspace,isExpanded:true,onChanged:_changeWorkspace,
    items:workspaces.map((item)=>DropdownMenuItem<String>(value:item['id'] as String,child:Text(item['name'] as String))).toList(),
  )),Expanded(child:FlutterMap(options:const MapOptions(initialCenter:LatLng(31.51,34.46),initialZoom:12),children:[TileLayer(urlTemplate:'https://tile.openstreetmap.org/{z}/{x}/{y}.png',userAgentPackageName:'org.geopulse.app'),MarkerLayer(markers:positioned.map((d)=>Marker(point:LatLng((d['lat'] as num).toDouble(),(d['lng'] as num).toDouble()),child:GestureDetector(onTap:()=>showModalBottomSheet(context:context,builder:(_)=>Padding(padding:const EdgeInsets.all(24),child:Text('${d['name']}\n${d['state']}\nSpeed ${d['speed']} m/s\nBattery ${d['battery_level']}%\nLast GPS ${d['recorded_at']}'))),child:Icon(Icons.navigation,color:d['state']=='moving'?Colors.tealAccent:Colors.amber)))).toList()),ExpandableAttributionLayer(
    alignment: Alignment.bottomRight,
    expandedBuilder: (context) => const Padding(
      padding: EdgeInsets.all(8),
      child: Text.rich(TextSpan(children: [
        TextSpan(text: '© OpenStreetMap contributors'),
      ])),
    ),
  )])),SizedBox(height:220,child:ListView(children:[ListTile(title:Text('${devices.length} devices · ${alerts.where((a)=>a['state']!='resolved').length} open alerts'),subtitle:Text(operatorStatus)),
  ...alerts.where((a)=>a['state']!='resolved').take(10).map((a)=>ListTile(leading:const Icon(Icons.notifications_outlined),
    title:Text(a['kind'] as String),subtitle:Text('${a['device_name']} · ${a['recorded_at']??a['created_at']}'))),
  ...devices.map((d)=>ListTile(leading:const Icon(Icons.local_shipping_outlined),title:Text(d['name']),subtitle:Text('${d['state']} · ${d['recorded_at']??'No signal'}')))]))]);}
}
