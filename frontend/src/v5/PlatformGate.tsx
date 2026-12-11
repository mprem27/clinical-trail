import {createContext,useCallback,useContext,useEffect,useRef,useState} from 'react';
import type {FormEvent,ReactNode} from 'react';
import {ArrowLeft,ArrowRight,Building2,Eye,EyeOff,FolderOpen,LogOut,Plus,Search,ShieldCheck,UserRound} from 'lucide-react';
import {VerificationGate} from '../v52/Verification';
import {DEMO} from '../api';
import {errorText,platformApi} from './client';
import {projectCapabilities,roleLabels} from './types';
import type {Bootstrap,Capability,Project,User} from './types';
import {applyPreferences,readPreferences} from './preferences';
import {clearWorkspaceSession,readWorkspaceIntent,resolveWorkspaceIntent,writeWorkspaceIntent} from './workspaceSession';
import './platform.css';

export type PlatformContextValue={bootstrap:Bootstrap;user:User;projects:Project[];project:Project;selectProject:(id:string)=>void;openProjects:()=>void;can:(capability:Capability)=>boolean;refresh:()=>Promise<void>;signOut:()=>Promise<void>};
const PlatformContext=createContext<PlatformContextValue|null>(null);
export function usePlatform(){const context=useContext(PlatformContext);if(!context)throw new Error('This screen must be inside PlatformGate.');return context}
export function PlatformNotice({children,error=false}:{children:ReactNode;error?:boolean}){return <div className={`v5-notice${error?' v5-error':''}`} role={error?'alert':'status'}>{children}</div>}
export function PlatformLoading({label='Loading project…'}:{label?:string}){return <div className="v5-loading" role="status"><span className="spinner"/>{label}</div>}

export function PlatformGate({children}:{children:(context:PlatformContextValue)=>ReactNode}){
  const [bootstrap,setBootstrap]=useState<Bootstrap|null>(null),[activeId,setActiveId]=useState(''),[launcher,setLauncher]=useState(true),[error,setError]=useState('');
  const [recovery,setRecovery]=useState<string|null>(()=>location.hash.startsWith('#reset-password?')?new URLSearchParams(location.hash.slice(16)).get('token'):null);
  const refresh=useCallback(async()=>{
    const data=await platformApi.bootstrap(),userId=data.user?.id||(!data.auth_required&&!data.setup_required?'local':null);
    const stored=readWorkspaceIntent(sessionStorage),intent=resolveWorkspaceIntent(stored,userId,data.projects.map(p=>p.id));
    // A stale identity or removed project invalidates its whole UI snapshot.
    if(!userId||(stored&&!intent.projectId)){clearWorkspaceSession(sessionStorage);if(!location.hash.startsWith('#accept-invite?'))history.replaceState(null,'',location.pathname+location.search)}
    writeWorkspaceIntent(sessionStorage,intent);
    setActiveId(intent.projectId);setLauncher(intent.view==='projects');setBootstrap(data);setError('');
  },[]);
  useEffect(()=>{refresh().catch(e=>setError(errorText(e)));const expired=()=>{clearWorkspaceSession(sessionStorage);history.replaceState(null,'',location.pathname+location.search);setLauncher(true);setActiveId('');refresh().catch(e=>setError(errorText(e)))};window.addEventListener('cti-session-expired',expired);applyPreferences(readPreferences());const scheme=window.matchMedia('(prefers-color-scheme: dark)'),changed=()=>applyPreferences(readPreferences());scheme.addEventListener('change',changed);return()=>{window.removeEventListener('cti-session-expired',expired);scheme.removeEventListener('change',changed)}},[refresh]);
  const selectProject=useCallback((id:string)=>{if(!bootstrap?.projects.some(project=>project.id===id))return;writeWorkspaceIntent(sessionStorage,{userId:bootstrap.user?.id||'local',projectId:id,view:'workspace'});setActiveId(id);setLauncher(false)},[bootstrap]);
  const openProjects=useCallback(()=>{if(bootstrap)writeWorkspaceIntent(sessionStorage,{userId:bootstrap.user?.id||'local',projectId:activeId,view:'projects'});setLauncher(true)},[bootstrap,activeId]);
  const signOut=useCallback(async()=>{await platformApi.logout();clearWorkspaceSession(sessionStorage);history.replaceState(null,'',location.pathname+location.search);setLauncher(true);setActiveId('');await refresh()},[refresh]);
  if(!bootstrap)return <div className="v5-root v5-gate-loading"><Brand/>{error?<><PlatformNotice error>{error}</PlatformNotice><button className="btn primary" onClick={()=>refresh().catch(e=>setError(errorText(e)))}>Retry connection</button></>:<PlatformLoading label="Opening your workspace…"/>}</div>;
  if(bootstrap.auth_required&&!bootstrap.setup_required&&recovery!==null)return <PasswordRecovery token={recovery} onBack={()=>{history.replaceState(null,'',location.pathname+location.search);setRecovery(null);refresh().catch(e=>setError(errorText(e)))}}/>;
  if(bootstrap.setup_required||(bootstrap.auth_required&&!bootstrap.user))return <AuthScreen setup={bootstrap.setup_required} onDone={refresh} onRecovery={()=>setRecovery('')}/>;
  const project=bootstrap.projects.find(p=>p.id===activeId),user=bootstrap.user||{id:'local',email:'',name:'Local researcher'};
  if(launcher||!project)return <VerificationGate><ProjectLauncher bootstrap={bootstrap} user={user} onOpen={selectProject} onSignOut={signOut} onCreated={async p=>{await refresh();writeWorkspaceIntent(sessionStorage,{userId:user.id,projectId:p.id,view:'workspace'});setActiveId(p.id);setLauncher(false)}}/></VerificationGate>;
  const capabilities=projectCapabilities(project);
  const context:PlatformContextValue={bootstrap,project,projects:bootstrap.projects,user,selectProject,openProjects,can:capability=>capabilities[capability],refresh,signOut};
  return <VerificationGate><PlatformContext.Provider value={context}>{children(context)}</PlatformContext.Provider></VerificationGate>;
}
function Brand(){return <div className="v5-auth-logo"><span className="brand-mark"><i/><i/></span><strong>Clinical Trial<br/>Intelligence Workbench</strong></div>}

function ProjectLauncher({bootstrap,user,onOpen,onSignOut,onCreated}:{bootstrap:Bootstrap;user:User;onOpen:(id:string)=>void;onSignOut:()=>Promise<void>;onCreated:(project:Project)=>Promise<void>}){
  const [search,setSearch]=useState(''),[role,setRole]=useState('all'),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const createRef=useRef<HTMLElement>(null),projects=bootstrap.projects.filter(p=>`${p.name} ${p.description||''}`.toLowerCase().includes(search.toLowerCase())&&(role==='all'||p.role===role));
  const leave=async()=>{setBusy(true);try{await onSignOut()}catch(e){setError(errorText(e))}finally{setBusy(false)}};
  return <div className="v5-root v5-launcher"><aside className="v5-launcher-sidebar"><Brand/><div className="v5-launcher-nav"><FolderOpen size={21}/>Projects</div>{!DEMO&&<button onClick={leave} disabled={busy}><LogOut size={19}/>Sign out</button>}</aside><main className="v5-launcher-main"><header className="v5-launcher-heading"><h1>Projects</h1><div><button className="btn primary" onClick={()=>{createRef.current?.scrollIntoView({behavior:'auto',block:'center'});createRef.current?.querySelector('input')?.focus()}}><Plus size={18}/>Create project</button><span className="v5-avatar" title={user.name}>{user.name.split(' ').map(word=>word[0]).slice(0,2).join('').toUpperCase()||<UserRound size={18}/>}</span></div></header>{error&&<PlatformNotice error>{error}</PlatformNotice>}{DEMO&&<PlatformNotice>Local preview · projects are stored in this browser.</PlatformNotice>}<div className="v5-launcher-filters"><label className="v5-search"><Search size={18}/><input aria-label="Search projects" placeholder="Search projects…" value={search} onChange={e=>setSearch(e.target.value)}/></label><label className="v5-role-filter"><span className="sr-only">Filter by role</span><select aria-label="Filter projects by role" value={role} onChange={e=>setRole(e.target.value)}><option value="all">All roles</option>{Object.entries(roleLabels).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label></div><div className="v5-launcher-projects">{projects.map(project=><article className="v5-launcher-project v5-card" key={project.id}><div className="v5-launcher-project-top"><div className="v5-folder-icon"><FolderOpen size={32}/></div><div><h2>{project.name}</h2><span>{roleLabels[project.role]}</span></div></div><p>{project.description||'No description'}</p><footer><span>{project.created_at?`Created ${new Date(project.created_at).toLocaleDateString()}`:'Research workspace'}</span><button className="btn primary" onClick={()=>onOpen(project.id)}>Open project<ArrowRight size={16}/></button></footer></article>)}</div>{!projects.length&&<div className="v5-empty v5-card"><FolderOpen size={30}/><h2>{bootstrap.projects.length?'No matching projects':'Create your first project'}</h2><p>{bootstrap.projects.length?'Try another search or role.':'Keep records, models and evidence together.'}</p></div>}<div className="v5-launcher-create"><section className="v5-card" ref={createRef}><header><h2>Create project</h2></header><div className="v5-card-body"><CreateProject onCreated={onCreated}/></div></section><section className="v5-card v5-launcher-account"><ShieldCheck size={35}/><h2>Your workspace</h2><p>{user.name}</p><span>{user.email}</span><div className="v5-launcher-access"><FolderOpen size={20}/><span>Project data and access stay with the selected team.</span></div></section></div></main></div>;
}

function PasswordRecovery({token,onBack}:{token:string;onBack:()=>void}){
  const [email,setEmail]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState('');
  const [message,setMessage]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{if(token)history.replaceState(null,'',location.pathname+location.search)},[token]);
  async function submit(event:FormEvent){
    event.preventDefault();setError('');
    if(token&&password!==confirmation){setError('The passwords must match.');return}
    setBusy(true);
    try{
      if(token){await platformApi.resetPassword(token,password);setPassword('');setConfirmation('');setMessage('Password updated. Sign in with your new password.')}
      else setMessage((await platformApi.forgotPassword(email)).message);
    }catch(cause){setError(errorText(cause))}finally{setBusy(false)}
  }
  return <div className="v5-root v5-gate-loading"><main className="v5-auth-form"><div className="v5-auth-inner"><Brand/><h2>{token?'Choose a new password':'Forgot your password?'}</h2>
    {error&&<PlatformNotice error>{error}</PlatformNotice>}{message?<PlatformNotice>{message}</PlatformNotice>:<form onSubmit={submit}>
      {token?<><label>New password<input required type="password" autoComplete="new-password" minLength={12} maxLength={256} value={password} onChange={event=>setPassword(event.target.value)}/></label>
        <label>Confirm new password<input required type="password" autoComplete="new-password" minLength={12} maxLength={256} value={confirmation} onChange={event=>setConfirmation(event.target.value)}/></label></>:<label>Account email<input required type="email" autoComplete="email" maxLength={254} value={email} onChange={event=>setEmail(event.target.value)}/></label>}
      <button className="btn primary" disabled={busy}>{busy?'Please wait…':token?'Update password':'Send reset link'}</button>
    </form>}<button type="button" className="text-btn v5-invite-switch" onClick={onBack}>Back to sign in</button></div></main></div>;
}

function AuthScreen({setup,onDone,onRecovery}:{setup:boolean;onDone:()=>Promise<void>;onRecovery:()=>void}){
  const tokenFromLink=location.hash.startsWith('#accept-invite?')?new URLSearchParams(location.hash.split('?')[1]).get('token')||'':'';
  const [invite,setInvite]=useState(!setup&&!!tokenFromLink),[email,setEmail]=useState(''),[password,setPassword]=useState(''),[visible,setVisible]=useState(false),[name,setName]=useState(''),[token,setToken]=useState(tokenFromLink),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const newPassword=setup||invite,strength=password.length>=16?3:password.length>=12?2:password.length?1:0;
  const submit=async(event:FormEvent)=>{event.preventDefault();setError('');setBusy(true);try{if(setup)await platformApi.setup({email,password,name,setup_token:token});else if(invite)await platformApi.acceptInvite({token,password,name});else await platformApi.login({email,password});if(invite)history.replaceState(null,'',location.pathname+location.search);await onDone()}catch(e){setError(errorText(e))}finally{setBusy(false)}};
  return <div className="v5-root v5-auth"><aside className="v5-auth-story"><Brand/><div><h1>A clearer view<br/>of the evidence.</h1><p>Trial records, transparent models and research conversations.</p><div className="v5-auth-points"><span><FolderOpen size={20}/>One home for your research</span><span><ShieldCheck size={20}/>Secure project access</span></div></div><span>Research decision support</span></aside><main className="v5-auth-form"><div className="v5-auth-inner"><h2>{setup?'Set up your workbench':invite?'Join your team':'Welcome back'}</h2><p>{setup?'Create your first owner account.':invite?'Accept your project invitation.':'Sign in to your research workspace.'}</p>{error&&<PlatformNotice error>{error}</PlatformNotice>}<form onSubmit={submit}>{newPassword&&<label>Your name<input required autoComplete="name" value={name} onChange={e=>setName(e.target.value)} maxLength={120}/></label>}{!invite&&<label>Email address<input required type="email" autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)} maxLength={254}/></label>}<label>{newPassword?'Create a password':'Password'}<div className="v5-password-input"><input required type={visible?'text':'password'} autoComplete={newPassword?'new-password':'current-password'} minLength={newPassword?12:1} value={password} onChange={e=>setPassword(e.target.value)} maxLength={256}/><button type="button" className="icon-btn" aria-label={visible?'Hide password':'Show password'} onClick={()=>setVisible(v=>!v)}>{visible?<EyeOff size={18}/>:<Eye size={18}/>}</button></div></label>{newPassword&&<><div className="v5-password-guidance"><div aria-hidden="true">{[1,2,3].map(n=><span key={n} className={strength>=n?'filled':''}/>)}</div><span>{password.length>=12?'Use a unique passphrase.':'At least 12 characters.'}</span></div><label>{setup?'Setup token':'Invitation token'}<input required type="password" autoComplete="off" value={token} maxLength={256} onChange={e=>setToken(e.target.value)}/></label>{setup&&<p className="v5-muted">Get the setup token from your server operator.</p>}</>}<button className="btn primary v5-submit" disabled={busy} type="submit">{busy?'Connecting…':setup?'Create owner account':invite?'Accept invitation':'Sign in'}<ArrowRight size={17}/></button></form>{!newPassword&&<button type="button" className="text-btn v5-invite-switch" onClick={onRecovery}>Forgot password?</button>}{!setup&&<button className="text-btn v5-invite-switch" onClick={()=>{setInvite(v=>!v);setError('');setPassword('')}}>{invite?'Back to sign in':'Join with an invitation'}</button>}<p className="v5-auth-footnote"><ShieldCheck size={15}/>Secure access to your team’s workspace</p></div></main></div>;
}

export function CreateProject({onCreated}:{onCreated?:(project:Project)=>Promise<void>|void}){
  const [name,setName]=useState(''),[description,setDescription]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const submit=async(e:FormEvent)=>{e.preventDefault();setBusy(true);setError('');try{const project=await platformApi.createProject({name:name.trim(),description:description.trim()});await onCreated?.(project);setName('');setDescription('')}catch(e){setError(errorText(e))}finally{setBusy(false)}};
  return <form className="v5-create-project" onSubmit={submit}>{error&&<PlatformNotice error>{error}</PlatformNotice>}<label>Project name<input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label><label>Description <span className="v5-muted">(optional)</span><textarea rows={3} maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label><button type="submit" className="btn primary" disabled={busy||!name.trim()}><Building2 size={17}/>{busy?'Creating…':'Create project'}</button></form>;
}

export function WorkspaceBar(){
  const {project,projects,selectProject,openProjects,user,signOut}=usePlatform(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const leave=async()=>{setBusy(true);try{await signOut()}catch(e){setError(errorText(e))}finally{setBusy(false)}};
  return <div className="v5-root v5-workspace-bar"><button className="text-btn v5-back-projects" onClick={openProjects}><ArrowLeft size={15}/>Projects</button><label><FolderOpen size={16}/><select aria-label="Active project" value={project.id} onChange={e=>selectProject(e.target.value)}>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label><span className="v5-role">{roleLabels[project.role]}</span>{!DEMO&&<button className="icon-btn" title={`Sign out ${user.name}`} aria-label={`Sign out ${user.name}`} disabled={busy} onClick={leave}><LogOut size={17}/></button>}{error&&<span role="alert" className="v5-inline-error">{error}</span>}</div>;
}
