type PagesFunction<Env = unknown> = (context: {
  request: Request;
  env: Env;
  next: () => Promise<Response>;
}) => Response | Promise<Response>;
