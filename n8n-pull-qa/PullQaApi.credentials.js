'use strict';
class PullQaApi {
  name = 'pullQaApi';
  displayName = 'Disposable Pull QA Identity';
  properties = ['apiKey','ca','cert','key'].map(name => ({displayName:name,name,type:'string',default:'',required:true,typeOptions:{password:true}}));
}
exports.PullQaApi=PullQaApi;
